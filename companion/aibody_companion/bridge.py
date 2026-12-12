"""Grok Bot bridge (version 61, queue protocol version 71): an optional second way to drive the AI character.

Two drivers, chosen with config.json ``ai.driver``:

  * ``direct`` (the default, unchanged): this app's own AI answers (speech recognition -> language model / realtime ->
    text to speech), exactly as up to version 60.
  * ``grok_bot``: Grok Bot (or any other external agent, "the consumer") is the brain. This app still listens
    (microphone, speech recognition, mute words, pose commands) and still speaks, but what the user says and the scene
    events go into the event queue below, which the consumer reads over the remote control's HTTP API on 127.0.0.1.

Version 71 (the character never stays silent):

  * Every event has an id and a state: ``pending`` -> ``claimed`` (a lease, ``POST /api/bridge/claim``) -> ``answered``
    (``POST /api/bridge/reply`` / ``/api/bridge/ack``), or ``fallback`` / ``expired``.
  * A claimed event whose lease runs out goes back to ``pending`` (claimed again, never lost, never answered twice:
    a reply is accepted once, from the consumer holding the lease).
  * No-silence guarantee (``ai.bridge.fallback_direct``, default true): a ``user_said`` event that nobody claims within
    ``claim_timeout_s`` (``no_consumer_timeout_s`` while no consumer polls at all), or that is not answered within
    ``answer_timeout_s``, is answered by this app itself through the normal direct path (xAI). A later reply for it
    is refused (409).
  * The version 61 calls stay: ``GET /api/bridge/events?after=&wait=`` (reading counts as "a consumer is there" and
    lifts the claim deadline of the events it returns) and ``POST /api/say`` without an event id (answers the oldest
    open ``user_said`` event).

The bridge needs the remote control (``remote.enabled``, token): without it ``grok_bot`` falls back to ``direct`` with
a warning. Switching back is one key (``ai.driver: "direct"``) and a restart of the app. See docs/GROK_BOT_BRIDGE.md.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, fields
from typing import Any

from .vamjson import as_bool, as_number

DIRECT = "direct"
GROK_BOT = "grok_bot"
DRIVERS = (DIRECT, GROK_BOT)

PROTOCOL_VERSION = 2  # 1 = version 61 (events only), 2 = version 71 (claim / lease / reply / ack / fallback)
MAX_EVENTS = 200  # kept for late readers; older ones are dropped (the reader sees the gap in the ids)
MAX_WAIT_S = 25.0  # version 61 long-poll limit; since version 71 ai.bridge.poll_timeout_max_s (default 60)
EVENT_TYPES = ("user_said", "scene_event", "plugin")
NEEDS_ANSWER = ("user_said",)  # the types the direct method answers when nobody else does

PENDING, CLAIMED, ANSWERED, FALLBACK, EXPIRED = "pending", "claimed", "answered", "fallback", "expired"
OPEN_STATES = (PENDING, CLAIMED)
ACK_RESULTS = ("done", "skip", "release", "fallback")
MAX_CLAIM = 50

# name -> (default, min, max); config.json ai.bridge.<name> (settings_file.py mirrors these, see test_version71.py)
LIMITS: dict[str, tuple[float, float, float]] = {
    "claim_timeout_s": (10.0, 0.5, 600.0),
    "no_consumer_timeout_s": (3.0, 0.0, 600.0),
    "answer_timeout_s": (60.0, 1.0, 3600.0),
    "lease_s": (30.0, 1.0, 3600.0),
    "poll_timeout_max_s": (60.0, 1.0, 300.0),
    "consumer_seen_s": (15.0, 1.0, 3600.0),
    "event_ttl_s": (600.0, 10.0, 86400.0),
    "max_events": (200, 10, 10000),
}


class BridgeError(ValueError):
    """A queue call that cannot be done; `status` is the HTTP status the server answers with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass
class BridgeSettings:
    claim_timeout_s: float = LIMITS["claim_timeout_s"][0]
    no_consumer_timeout_s: float = LIMITS["no_consumer_timeout_s"][0]
    answer_timeout_s: float = LIMITS["answer_timeout_s"][0]
    lease_s: float = LIMITS["lease_s"][0]
    poll_timeout_max_s: float = LIMITS["poll_timeout_max_s"][0]
    consumer_seen_s: float = LIMITS["consumer_seen_s"][0]
    event_ttl_s: float = LIMITS["event_ttl_s"][0]
    max_events: int = int(LIMITS["max_events"][0])
    fallback_direct: bool = True

    @classmethod
    def from_config(cls, section: Any) -> BridgeSettings:
        """config.json ai.bridge (missing / bad values = defaults, numbers clamped to LIMITS)."""
        out = cls()
        if not isinstance(section, dict):
            return out
        for f in fields(cls):
            if f.name not in section:
                continue
            if f.name == "fallback_direct":
                flag = as_bool(section[f.name])
                if flag is not None:
                    out.fallback_direct = flag
                continue
            number = as_number(section[f.name])
            if number is None or number != number:
                continue
            _, lo, hi = LIMITS[f.name]
            number = min(max(float(number), lo), hi)
            setattr(out, f.name, int(round(number)) if f.name == "max_events" else number)
        return out

    def as_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


def normalize_driver(value: Any) -> str:
    """'direct' or 'grok_bot' (anything else, also empty, is the direct method)."""
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return GROK_BOT if text in (GROK_BOT, "grokbot") else DIRECT


def _consumer_name(value: Any) -> str:
    text = str(value or "").strip()[:64]
    return text or "consumer"


class BridgeQueue:
    """Thread-safe event queue with increasing ids, states and leases.

    The main loop pushes (``push``) and calls ``due()`` every tick (lease expiry, deadlines, fallbacks); the HTTP
    threads read (``since``), claim, reply and ack. Event times and deadlines use `clock` (the app's clock, Unix
    seconds); long-poll waiting uses real time.
    """

    def __init__(self, clock: Callable[[], float] = time.time, max_events: int = MAX_EVENTS,
                 settings: BridgeSettings | None = None, wall: Callable[[], float] = time.time):
        self._clock = clock
        self._wall = wall  # the events' "time" field (Unix seconds, as in version 61)
        self.settings = settings or BridgeSettings(max_events=max_events)
        if settings is None:
            self.settings.max_events = max_events
        self._events: list[dict[str, Any]] = []
        self._next_id = 1
        self._cond = threading.Condition()
        self._polling = 0  # long-polls waiting right now
        self._last_poll: float | None = None
        self._consumer = ""
        self._counts = {"pushed": 0, "claimed": 0, "answered": 0, "fallback": 0, "expired": 0, "redelivered": 0}
        self._config_seen: Any = object()

    # -- settings ------------------------------------------------------------------------------------

    def configure(self, section: Any) -> None:
        """Applies config.json ai.bridge (cheap when unchanged; called from the main loop)."""
        if section == self._config_seen:
            return
        self._config_seen = dict(section) if isinstance(section, dict) else section
        with self._cond:
            self.settings = BridgeSettings.from_config(section)

    # -- helpers (lock held) ---------------------------------------------------------------------------

    def _find(self, event_id: int) -> dict[str, Any]:
        for e in self._events:
            if e["id"] == event_id:
                return e
        raise BridgeError(f"no event {event_id} (unknown, or dropped after event_ttl_s)", 404)

    def _public(self, e: dict[str, Any]) -> dict[str, Any]:
        """The event as the consumer sees it: deadlines as seconds from now (the app's clock is not wall time)."""
        now = self._clock()
        out = {k: v for k, v in e.items() if not k.startswith("_")}
        out["age_s"] = round(now - float(e["_t"]), 3)
        if e["state"] in OPEN_STATES:
            if e["state"] == PENDING and not e.get("_seen"):
                out["claim_in_s"] = round(max(0.0, float(e["_claim_by"]) - now), 3)
            out["answer_in_s"] = round(max(0.0, float(e["_answer_by"]) - now), 3)
            if e["state"] == CLAIMED:
                out["lease_left_s"] = round(max(0.0, float(e["_lease_until"]) - now), 3)
        return out

    def _consumer_connected(self, now: float) -> bool:
        if self._polling > 0:
            return True
        return self._last_poll is not None and now - self._last_poll <= self.settings.consumer_seen_s

    def _seen(self, consumer: str) -> None:
        self._last_poll = self._clock()
        if consumer:
            self._consumer = consumer

    def _prune(self, now: float) -> None:
        ttl = self.settings.event_ttl_s
        self._events = [e for e in self._events
                        if e["state"] in OPEN_STATES or now - float(e.get("_finished") or e["_t"]) < ttl]
        excess = len(self._events) - int(self.settings.max_events)
        if excess > 0:  # oldest finished first, then the oldest of all
            done = [e for e in self._events if e["state"] not in OPEN_STATES][:excess]
            drop = {id(e) for e in done}
            if len(drop) < excess:
                rest = [e for e in self._events if id(e) not in drop]
                drop |= {id(e) for e in rest[: excess - len(drop)]}
            self._events = [e for e in self._events if id(e) not in drop]

    def _finish(self, e: dict[str, Any], state: str, now: float, by: str = "", note: str = "") -> None:
        e["state"] = state
        e["_finished"] = now
        e.pop("_lease_until", None)
        if by:
            e["answered_by"] = by
        if note:
            e["note"] = note
        self._counts[state] = self._counts.get(state, 0) + 1
        self._cond.notify_all()

    def _check_owner(self, e: dict[str, Any], consumer: str, now: float) -> None:
        if e["state"] not in OPEN_STATES:
            raise BridgeError(f"event {e['id']} is already {e['state']}"
                              + (" (this app answered it itself: the answer time ran out)" if e["state"] == FALLBACK else ""),
                              409)
        if e["state"] == CLAIMED and e.get("consumer") not in (None, consumer) and now < float(e.get("_lease_until") or 0):
            raise BridgeError(f"event {e['id']} is claimed by {e.get('consumer')!r} until its lease ends", 409)

    # -- the main loop ---------------------------------------------------------------------------------

    @property
    def last_id(self) -> int:
        with self._cond:
            return self._next_id - 1

    def push(self, type_: str, **fields_: Any) -> dict[str, Any]:
        if type_ not in EVENT_TYPES:
            raise ValueError(f"unknown bridge event type {type_!r}")
        with self._cond:
            now = self._clock()
            s = self.settings
            needs = type_ in NEEDS_ANSWER
            event: dict[str, Any] = {"id": self._next_id, "type": type_, "time": round(self._wall(), 3), **fields_,
                                     "state": PENDING, "needs_answer": needs, "attempts": 0,
                                     "_t": now, "_claim_by": now + s.claim_timeout_s,
                                     "_answer_by": now + s.answer_timeout_s}
            # nobody polls at all: answer after no_consumer_timeout_s instead of claim_timeout_s
            event["_no_consumer_by"] = None if self._consumer_connected(now) else now + s.no_consumer_timeout_s
            self._next_id += 1
            self._events.append(event)
            self._counts["pushed"] += 1
            self._prune(now)
            self._cond.notify_all()
            return self._public(event)

    def due(self) -> list[dict[str, Any]]:
        """Called every tick: expired leases go back to pending; returns the user_said events this app must now
        answer itself (marked ``fallback``). Without ai.bridge.fallback_direct they are marked ``expired`` instead."""
        out: list[dict[str, Any]] = []
        with self._cond:
            now = self._clock()
            s = self.settings
            for e in self._events:
                if e["state"] == CLAIMED and now >= float(e.get("_lease_until") or 0):
                    e["state"] = PENDING
                    e.pop("_lease_until", None)
                    self._counts["redelivered"] += 1
                    self._cond.notify_all()
                if e["state"] not in OPEN_STATES:
                    continue
                late = now >= float(e["_answer_by"])
                if e["state"] == PENDING and not e.get("_seen"):
                    late = late or now >= float(e["_claim_by"])
                    nc = e.get("_no_consumer_by")
                    if nc is not None and now >= nc and not self._consumer_connected(now):
                        late = True
                if not late:
                    continue
                if e["needs_answer"] and s.fallback_direct:
                    self._finish(e, FALLBACK, now, by="direct", note="no answer in time: this app answered")
                    out.append(self._public(e))
                else:
                    self._finish(e, EXPIRED, now, note="no answer in time")
            self._prune(now)
        return out

    # -- the consumer (HTTP threads) -------------------------------------------------------------------

    def _wait_cap(self, wait_s: float) -> float:
        return max(0.0, min(float(wait_s), float(self.settings.poll_timeout_max_s)))

    def since(self, after: int, wait_s: float = 0.0, consumer: str = "") -> list[dict[str, Any]]:
        """Version 61 read: the events with an id above `after` (oldest first), waiting up to wait_s for one. The
        returned open events count as seen (their claim deadline no longer applies, the answer deadline does)."""
        wait_s = self._wait_cap(wait_s)
        deadline = time.monotonic() + wait_s
        with self._cond:
            self._polling += 1
            try:
                while True:
                    found = [e for e in self._events if e["id"] > after]
                    left = deadline - time.monotonic()
                    if found or left <= 0:
                        break
                    self._cond.wait(timeout=left)
                self._seen(consumer)
                for e in found:
                    if e["state"] in OPEN_STATES:
                        e["_seen"] = True
                return [self._public(e) for e in found]
            finally:
                self._polling -= 1

    def claim(self, consumer: str = "", max_events: int = 10, wait_s: float = 0.0, lease_s: float | None = None,
              types: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        """Claims up to max_events pending events (oldest first), waiting up to wait_s for one. Each gets a lease of
        lease_s seconds (default ai.bridge.lease_s); answer (reply / ack) before it ends or extend it."""
        consumer = _consumer_name(consumer)
        max_events = max(1, min(int(max_events), MAX_CLAIM))
        wait_s = self._wait_cap(wait_s)
        deadline = time.monotonic() + wait_s
        with self._cond:
            lo, hi = LIMITS["lease_s"][1], LIMITS["lease_s"][2]
            lease = self.settings.lease_s if lease_s is None else min(max(float(lease_s), lo), hi)
            self._polling += 1
            try:
                while True:
                    found = [e for e in self._events if e["state"] == PENDING
                             and (types is None or e["type"] in types)][:max_events]
                    left = deadline - time.monotonic()
                    if found or left <= 0:
                        break
                    self._cond.wait(timeout=left)
                now = self._clock()
                self._seen(consumer)
                for e in found:
                    e["state"] = CLAIMED
                    e["consumer"] = consumer
                    e["attempts"] = int(e.get("attempts") or 0) + 1
                    e["_lease_until"] = now + lease
                    e["_seen"] = True
                    self._counts["claimed"] += 1
                return [self._public(e) for e in found]
            finally:
                self._polling -= 1

    def extend(self, event_id: int, consumer: str = "", lease_s: float | None = None,
               answer_s: float | None = None) -> dict[str, Any]:
        """Keeps a claim: a new lease from now (lease_s) and optionally a later answer deadline (answer_s from now)."""
        consumer = _consumer_name(consumer)
        with self._cond:
            now = self._clock()
            e = self._find(event_id)
            self._check_owner(e, consumer, now)
            lo, hi = LIMITS["lease_s"][1], LIMITS["lease_s"][2]
            lease = self.settings.lease_s if lease_s is None else min(max(float(lease_s), lo), hi)
            e.update(state=CLAIMED, consumer=consumer, _lease_until=now + lease, _seen=True)
            if answer_s is not None:
                a_lo, a_hi = LIMITS["answer_timeout_s"][1], LIMITS["answer_timeout_s"][2]
                e["_answer_by"] = now + min(max(float(answer_s), a_lo), a_hi)
            self._seen(consumer)
            return self._public(e)

    def check_reply(self, event_id: int, consumer: str = "") -> None:
        """Raises BridgeError (404 / 409) if a reply for this event would be refused; changes nothing."""
        consumer = _consumer_name(consumer)
        with self._cond:
            self._check_owner(self._find(event_id), consumer, self._clock())

    def finish(self, event_id: int, consumer: str = "", result: str = "done") -> dict[str, Any]:
        """Ends an event: done / skip (answered, by the consumer; skip = on purpose without words), release (back to
        pending for another consumer), fallback (this app answers it itself now: returned with state fallback)."""
        consumer = _consumer_name(consumer)
        if result not in ACK_RESULTS:
            raise BridgeError(f"'result' must be one of {', '.join(ACK_RESULTS)}")
        with self._cond:
            now = self._clock()
            e = self._find(event_id)
            self._check_owner(e, consumer, now)
            self._seen(consumer)
            if result == "release":
                e["state"] = PENDING
                e.pop("_lease_until", None)
                e.pop("consumer", None)
                self._cond.notify_all()
            elif result == "fallback":
                if e["needs_answer"]:
                    self._finish(e, FALLBACK, now, by="direct", note=f"{consumer} asked this app to answer")
                else:
                    self._finish(e, EXPIRED, now, note=f"{consumer}: fallback (nothing to answer)")
            else:
                self._finish(e, ANSWERED, now, by=consumer, note="skipped on purpose" if result == "skip" else "")
            return self._public(e)

    def answer_oldest_open(self, by: str = "say") -> int:
        """Version 61 compatibility: a POST /api/say without an event id answers the oldest open user_said event.
        Returns its id (0 = none was open)."""
        with self._cond:
            now = self._clock()
            for e in self._events:
                if e["state"] in OPEN_STATES and e["needs_answer"]:
                    self._finish(e, ANSWERED, now, by=by, note="answered with /api/say (no event id)")
                    return int(e["id"])
        return 0

    def drop_late_say(self, window_s: float = 30.0) -> int:
        """Version 74 (SOP-39, no double replies): True-ish (the event id) when a /api/say without an event id arrives
        while NO user_said event is open and the newest one was already answered by the direct fallback within window_s:
        that /api/say is Grok Bot's late answer to the same utterance and must not be spoken a second time. Only the first
        late /api/say per event is dropped (a later one is a new, proactive line). 0 = speak it."""
        with self._cond:
            now = self._clock()
            newest = None
            for e in self._events:
                if not e["needs_answer"]:
                    continue
                if e["state"] in OPEN_STATES:
                    return 0
                newest = e
            if newest is None or newest["state"] != FALLBACK or newest.get("_late_say_dropped"):
                return 0
            if now - float(newest.get("_finished", 0.0)) > window_s:
                return 0
            newest["_late_say_dropped"] = True
            return int(newest["id"])

    def get(self, event_id: int) -> dict[str, Any]:
        with self._cond:
            return self._public(self._find(event_id))

    def status(self) -> dict[str, Any]:
        with self._cond:
            now = self._clock()
            pending = [e for e in self._events if e["state"] == PENDING]
            claimed = [e for e in self._events if e["state"] == CLAIMED]
            return {
                "protocol": PROTOCOL_VERSION,
                "depth": len(pending),
                "pending": len(pending),
                "claimed": len(claimed),
                "oldest_open_age_s": round(now - min(float(e["_t"]) for e in pending + claimed), 3)
                if pending or claimed else None,
                "consumer_connected": self._consumer_connected(now),
                "consumer": self._consumer,
                "polling": self._polling,
                "last_poll_age_s": round(now - self._last_poll, 3) if self._last_poll is not None else None,
                "last_id": self._next_id - 1,
                "kept": len(self._events),
                "counts": dict(self._counts),
                "settings": self.settings.as_dict(),
            }
