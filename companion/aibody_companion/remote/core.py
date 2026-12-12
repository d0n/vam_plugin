"""Actions, validation, the thread-safe queue and the status snapshot shared by the HTTP and OSC servers."""
from __future__ import annotations

import logging
import queue
import threading
from typing import TYPE_CHECKING, Any

from .. import __version__
from ..bridge import ACK_RESULTS, BridgeError
from ..vamjson import as_bool, as_number

if TYPE_CHECKING:
    from ..orchestrator import Companion

log = logging.getLogger(__name__)

LOOPBACK = "127.0.0.1"  # the only address either server binds
MAX_PENDING = 50  # queued actions; more are refused ("busy")
MAX_TEXT_CHARS = 1000
STATUS_INTERVAL_S = 0.5
PTT_ACTIONS = ("start", "stop", "toggle")

# action name -> what it does (also served by GET /api/status)
ACTIONS: dict[str, str] = {
    "say": "speak exactly this text (text to speech, no language model); params: text, interrupt (false)",
    "ask": "ask the AI as if the user had typed it; params: text",
    "expression": "show an expression; params: name, intensity (1.0), blend (0.4 s), hold (seconds, optional)",
    "gesture": "play a gesture from gestures.json; params: name",
    "pose": "run a pose command (the same exact-match gate as typed input); params: name = the command text, e.g. 'Sit Down'",
    "stop": "stop speaking and drop the answer being prepared; no params",
    "event": "tell the AI about a scene event (like the plugin's 'Scene event'); params: text",
    "ptt": "push-to-talk; params: action (start|stop|toggle)",
    "mute": "version 74: mute or unmute the AI (stop talking and listening, like the plugin's 'Mute AI'); params: muted "
            "(true|false) or command ('Carina tranquilo' = mute, 'Carina seg\u00fan' = unmute)",
}

# version 74 (SOP-39): the spoken switch words of the companion Carina, accepted by POST /api/mute {"command": ...}
# (matched without case and accents: "Carina segun" works too)
MUTE_COMMANDS: dict[str, bool] = {"carina tranquilo": True, "carina segun": False}
LATE_SAY_WINDOW_S = 30.0  # version 74: see Bridge.drop_late_say


def mute_command(text: str) -> bool | None:
    """Version 74: 'Carina tranquilo' -> True (mute), 'Carina según' -> False (unmute), anything else -> None."""
    import unicodedata
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(c))
    plain = " ".join(plain.lower().replace(",", " ").replace(".", " ").replace("!", " ").split())
    return MUTE_COMMANDS.get(plain)


# version 71: what a bridge reply may run (POST /api/bridge/reply "actions"); not ask / event / ptt (they would loop back)
REPLY_ACTIONS = ("say", "expression", "gesture", "pose", "stop")
MAX_REPLY_ACTIONS = 10


class RemoteError(ValueError):
    """A request that cannot be run (bad parameters, unknown name, queue full). The message is shown to the caller.
    `status` is the HTTP status (400; 404 / 409 for bridge events that are unknown / already answered or claimed)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _text(params: dict[str, Any], key: str = "text") -> str:
    value = params.get(key)
    if not isinstance(value, str) or not value.strip():
        raise RemoteError(f"'{key}' must be a non-empty string")
    value = value.strip()
    if len(value) > MAX_TEXT_CHARS:
        raise RemoteError(f"'{key}' is longer than {MAX_TEXT_CHARS} characters")
    return value


def _number(params: dict[str, Any], key: str, default: float | None, lo: float, hi: float) -> float | None:
    if key not in params or params[key] is None:
        return default
    value = as_number(params[key])
    if value is None:
        raise RemoteError(f"'{key}' must be a number")
    if not lo <= value <= hi:
        raise RemoteError(f"'{key}' must be from {lo:g} to {hi:g}")
    return float(value)


def parse_action(name: str, params: Any) -> dict[str, Any]:
    """Checks one action's shape and returns the normalized parameters. Raises RemoteError."""
    if name not in ACTIONS:
        raise RemoteError(f"unknown action {name!r}; known: {', '.join(ACTIONS)}")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise RemoteError("the parameters must be a JSON object")
    if name in ("say", "ask", "event"):
        out: dict[str, Any] = {"text": _text(params)}
        if name == "say":
            flag = as_bool(params.get("interrupt", False))
            if flag is None:
                raise RemoteError("'interrupt' must be true/false")
            out["interrupt"] = flag
        return out
    if name in ("gesture", "pose"):
        return {"name": _text(params, "name")}
    if name == "expression":
        out = {"name": _text(params, "name"),
               "intensity": _number(params, "intensity", 1.0, 0.0, 1.0),
               "blend": _number(params, "blend", 0.4, 0.0, 10.0)}
        hold = _number(params, "hold", None, 0.0, 600.0)
        if hold is not None:
            out["hold"] = hold
        return out
    if name == "ptt":
        action = str(params.get("action") or "").strip().lower()
        if action not in PTT_ACTIONS:
            raise RemoteError(f"'action' must be one of {', '.join(PTT_ACTIONS)}")
        return {"action": action}
    if name == "mute":
        if params.get("command") not in (None, ""):
            muted = mute_command(str(params.get("command")))
            if muted is None:
                raise RemoteError("'command' must be 'Carina tranquilo' (mute) or 'Carina seg\u00fan' (unmute)")
            return {"muted": muted, "by": str(params.get("command")).strip()[:40]}
        flag = as_bool(params.get("muted"))
        if flag is None:
            raise RemoteError("give 'muted' (true|false) or 'command' ('Carina tranquilo' / 'Carina seg\u00fan')")
        return {"muted": flag, "by": "api"}
    return {}  # stop


HTTP_RESTART_MIN_S = 1.0  # version 75: first retry after the HTTP listener thread died
HTTP_RESTART_MAX_S = 60.0  # backoff doubles up to this
HTTP_STABLE_S = 60.0  # a listener alive this long after a restart resets the backoff


class RemoteControl:
    """Settings, the action queue and the status snapshot. start() opens the servers, process() (main loop) runs actions."""

    def __init__(self, settings: dict[str, Any]):
        self.enabled = as_bool(settings.get("enabled", False)) is True
        self.http_port = int(as_number(settings.get("http_port", 38438)) or 0)
        self.osc_port = int(as_number(settings.get("osc_port", 0)) or 0)
        self.token = str(settings.get("token") or "").strip()
        self._queue: queue.Queue[tuple[str, dict[str, Any], str]] = queue.Queue(maxsize=MAX_PENDING)
        self._lock = threading.Lock()
        self._status: dict[str, Any] = {"version": __version__, "plugin_connected": False, "actions": dict(ACTIONS)}
        self._known: dict[str, list[str]] = {"expressions": [], "gestures": [], "poses": []}
        self._last_status = -1e9
        self._last_action: dict[str, Any] = {}
        self._http: Any = None
        self._osc: Any = None
        self.errors: list[str] = []  # why a server could not start
        # version 61: the Grok Bot bridge's event queue (bridge.BridgeQueue), set by cli.start_remote; read by
        # GET /api/bridge/events. None = no bridge (the route answers 404).
        self.bridge: Any = None
        self._reply_lock = threading.Lock()
        self._fallbacks: queue.Queue[dict[str, Any]] = queue.Queue()  # version 71: ack result "fallback"
        self._driver: dict[str, Any] = {"requested": "direct", "active": "direct", "note": "", "last_event": 0}
        # version 75 (SOP-42 layer 1): HTTP listener watchdog - restart with backoff when its thread died
        self._http_backoff = HTTP_RESTART_MIN_S
        self._http_retry_at = 0.0
        self._http_since = 0.0

    # -- start / stop ------------------------------------------------------------------------------

    def start(self) -> list[str]:
        """Opens the servers (nothing if disabled). Returns human-readable lines for the console."""
        lines: list[str] = []
        if not self.enabled:
            return lines
        from .http_server import HttpServer
        from .osc import OscServer

        if len(self.token) < 16:
            self.errors.append("remote.token is missing or shorter than 16 characters: the HTTP API stays off")
        else:
            self._http = HttpServer(self, self.http_port)
            try:
                self._http.start()
                lines.append(f"Remote control: web page and HTTP API on http://{LOOPBACK}:{self._http.port}/ "
                             "(this computer only; the token is remote.token in config.json)")
            except OSError as e:
                self._http = None
                self.errors.append(f"remote HTTP port {self.http_port} could not be opened ({e}); the HTTP API stays off")
        if self.osc_port > 0:
            self._osc = OscServer(self, self.osc_port)
            try:
                self._osc.start()
                lines.append(f"Remote control: OSC on udp://{LOOPBACK}:{self._osc.port} (this computer only; no token) - "
                             "addresses /aibody/<action>, see docs/REMOTE.md")
            except OSError as e:
                self._osc = None
                self.errors.append(f"remote OSC port {self.osc_port} could not be opened ({e}); OSC stays off")
        return lines

    def stop(self) -> None:
        for server in (self._http, self._osc):
            if server is not None:
                server.stop()
        self._http = self._osc = None

    def check_http(self, now: float) -> bool:
        """Version 75 (SOP-42 layer 1): if the HTTP listener thread died while the companion runs, rebind it with
        backoff (1 s, 2 s, 4 s ... 60 s). Returns True when it was restarted now."""
        http = self._http
        if http is None or http.stopping:
            return False
        if http.alive:
            if now - self._http_since >= HTTP_STABLE_S:
                self._http_backoff = HTTP_RESTART_MIN_S
            return False
        if now < self._http_retry_at:
            return False
        try:
            http.restart()
        except OSError as e:
            self._http_retry_at = now + self._http_backoff
            log.warning("Remote HTTP listener is down and could not be reopened on port %s (%s); next try in %.0f s",
                        self.http_port, e, self._http_backoff)
            self._http_backoff = min(self._http_backoff * 2, HTTP_RESTART_MAX_S)
            return False
        self._http_since = now
        self._http_retry_at = now + self._http_backoff
        self._http_backoff = min(self._http_backoff * 2, HTTP_RESTART_MAX_S)
        log.warning("Remote HTTP listener thread had stopped: reopened on http://%s:%d/ (restart %d)",
                    LOOPBACK, http.port, http.restarts)
        return True

    @property
    def http_bound_port(self) -> int:
        return self._http.port if self._http is not None else 0

    @property
    def osc_bound_port(self) -> int:
        return self._osc.port if self._osc is not None else 0

    # -- from the server threads -------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._status)

    def _canonical(self, kind: str, name: str) -> str:
        """The exact spelling the plugin lists (case-insensitive match); unknown names are refused once the lists are known."""
        names = self._known.get(kind) or []
        if not names:
            return name  # plugin not connected yet: the plugin decides
        for known in names:
            if known == name or known.lower() == name.lower():
                return known
        sample = ", ".join(names[:12]) + (" ..." if len(names) > 12 else "")
        raise RemoteError(f"unknown {kind[:-1]} {name!r}; the character has: {sample}")

    def _clean(self, name: str, params: Any) -> dict[str, Any]:
        clean = parse_action(name, params)
        with self._lock:
            if name == "expression":
                clean["name"] = self._canonical("expressions", clean["name"])
            elif name == "gesture":
                clean["name"] = self._canonical("gestures", clean["name"])
        return clean

    def submit(self, name: str, params: Any, source: str = "http") -> None:
        """Validates an action and queues it for the main loop. Raises RemoteError."""
        clean = self._clean(name, params)
        if name == "say" and self.bridge is not None and source in ("http", "osc"):
            # version 74: Grok Bot's late /api/say for an utterance the direct fallback has already answered is dropped
            late = self.bridge.drop_late_say(LATE_SAY_WINDOW_S)
            if late:
                raise RemoteError(f"not spoken: bridge event {late} was already answered by the direct fallback "
                                  "(no double reply); answer the next user_said event", 409)
        try:
            self._queue.put_nowait((name, clean, source))
        except queue.Full:
            raise RemoteError("busy: too many actions waiting") from None
        if name == "say" and self.bridge is not None and source in ("http", "osc"):
            # version 71: a version 61 consumer answers with /api/say (no event id): that answers the oldest open
            # user_said event, so the direct fallback does not speak a second answer
            self.bridge.answer_oldest_open(by=f"/api/say ({source})")

    # -- the bridge (version 71; docs/GROK_BOT_BRIDGE.md) -----------------------------------------------

    def _need_bridge(self) -> Any:
        if self.bridge is None:
            raise RemoteError("the Grok Bot bridge is not available", 404)
        return self.bridge

    def bridge_status(self) -> dict[str, Any]:
        bridge = self._need_bridge()
        with self._lock:
            driver = dict(self._driver)
        return {"driver": driver, "bridge": bridge.status()}

    def bridge_claim(self, params: dict[str, Any]) -> dict[str, Any]:
        bridge = self._need_bridge()
        wait = _number(params, "wait", 0.0, 0.0, 3600.0)
        lease = _number(params, "lease", None, 0.0, 86400.0)
        count = _number(params, "max", 10.0, 1.0, 50.0)
        types = params.get("types")
        if types is not None:
            if isinstance(types, str):
                types = [t.strip() for t in types.split(",") if t.strip()]
            if not isinstance(types, list) or not all(isinstance(t, str) for t in types):
                raise RemoteError("'types' must be a list of event types")
            types = tuple(types)
        events = bridge.claim(str(params.get("consumer") or ""), int(count or 10), float(wait or 0.0), lease, types)
        with self._lock:
            driver = dict(self._driver)
        return {"events": events, "last_id": bridge.last_id, "driver": driver}

    def bridge_extend(self, params: dict[str, Any]) -> dict[str, Any]:
        bridge = self._need_bridge()
        event_id = _event_id(params)
        try:
            event = bridge.extend(event_id, str(params.get("consumer") or ""), _number(params, "lease", None, 0.0, 86400.0),
                                  _number(params, "answer_timeout", None, 0.0, 86400.0))
        except BridgeError as e:
            raise RemoteError(str(e), e.status) from None
        return {"event": event}

    def bridge_ack(self, params: dict[str, Any]) -> dict[str, Any]:
        bridge = self._need_bridge()
        event_id = _event_id(params)
        result = str(params.get("result") or "done").strip().lower()
        if result not in ACK_RESULTS:
            raise RemoteError(f"'result' must be one of {', '.join(ACK_RESULTS)}")
        try:
            event = bridge.finish(event_id, str(params.get("consumer") or ""), result)
        except BridgeError as e:
            raise RemoteError(str(e), e.status) from None
        if event["state"] == "fallback":
            self._fallbacks.put(event)  # answered by the main loop (Companion.bridge_fallback)
        return {"event": event}

    def bridge_reply(self, params: dict[str, Any]) -> dict[str, Any]:
        """POST /api/bridge/reply: the answer to one event (speech and / or body actions), accepted once."""
        bridge = self._need_bridge()
        event_id = _event_id(params)
        consumer = str(params.get("consumer") or "")
        actions: list[tuple[str, dict[str, Any]]] = []
        for key in ("pose", "expression", "gesture"):  # shorthands, run before the words
            value = params.get(key)
            if value is None or value == "":
                continue
            actions.append((key, self._clean(key, {"name": value} if isinstance(value, str) else value)))
        extra = params.get("actions") or []
        if not isinstance(extra, list) or len(extra) > MAX_REPLY_ACTIONS:
            raise RemoteError(f"'actions' must be a list of at most {MAX_REPLY_ACTIONS} objects")
        for item in extra:
            if not isinstance(item, dict) or str(item.get("action") or "") not in REPLY_ACTIONS:
                raise RemoteError(f"every entry of 'actions' needs \"action\": one of {', '.join(REPLY_ACTIONS)}")
            name = str(item["action"])
            actions.append((name, self._clean(name, item.get("params") or {})))
        if params.get("text") not in (None, ""):
            actions.append(("say", parse_action("say", {"text": params.get("text"),
                                                       "interrupt": params.get("interrupt", False)})))
        done = as_bool(params.get("done", True))
        if done is None:
            raise RemoteError("'done' must be true/false")
        with self._reply_lock:
            try:
                bridge.check_reply(event_id, consumer)
            except BridgeError as e:
                raise RemoteError(str(e), e.status) from None
            if self._queue.qsize() + len(actions) > MAX_PENDING:
                raise RemoteError("busy: too many actions waiting; reply again", 503)
            try:
                event = (bridge.finish(event_id, consumer, "done") if done
                         else bridge.extend(event_id, consumer, _number(params, "lease", None, 0.0, 86400.0)))
            except BridgeError as e:
                raise RemoteError(str(e), e.status) from None
            for name, clean in actions:
                self._queue.put_nowait((name, clean, "bridge"))
        return {"event": event, "actions": [name for name, _ in actions]}

    # -- main loop ---------------------------------------------------------------------------------

    def process(self, app: Companion) -> None:
        """Runs the queued actions and refreshes the status snapshot. Called from Companion.tick()."""
        now = app.clock_now()
        if self.enabled:
            self.check_http(now)
        if self.enabled and now - self._last_status >= STATUS_INTERVAL_S:
            self._last_status = now
            self._publish(app)
        while True:  # version 71: a consumer asked this app to answer an event itself
            try:
                event = self._fallbacks.get_nowait()
            except queue.Empty:
                break
            if hasattr(app, "bridge_fallback"):
                app.bridge_fallback(event)
        while True:
            try:
                name, params, source = self._queue.get_nowait()
            except queue.Empty:
                return
            try:
                self._run(app, name, params)
            except Exception:  # noqa: BLE001 - one bad action must not stop the main loop
                log.exception("Remote action %s (%s) failed", name, source)

    def _publish(self, app: Companion) -> None:
        lists = app.body_lists()
        vocabulary, pose_names = app.pose_vocabulary(), app.pose_names()
        with self._lock:
            self._known = {"expressions": list(lists.expressions), "gestures": list(lists.gestures), "poses": []}
            self._status = {
                "version": __version__,
                "plugin_connected": bool(app.transport.connected),
                "link": app.transport.link,
                "mode": app.mode_info(),
                "turn": app.turn_status,
                "mic": app.mic_state(),
                "persona": app.persona_in_use,
                "expressions": list(lists.expressions),
                "gestures": list(lists.gestures),
                # version 59: every pose command runs (a missing or broken pose file gets a substitute pose)
                "poses": [e["command"] for e in vocabulary.entries],
                "last_action": dict(self._last_action),
                "actions": dict(ACTIONS),
                # version 61: direct method or Grok Bot bridge
                "driver": app.driver_info() if hasattr(app, "driver_info") else dict(self._driver),
                # version 71: queue depth, consumer connected / last poll (also GET /api/bridge/status)
                "bridge": self.bridge.status() if self.bridge is not None else None,
            }
            self._driver = dict(self._status["driver"])

    def bridge_events(self, after: int, wait_s: float, consumer: str = "") -> dict[str, Any]:
        """GET /api/bridge/events (version 61): the events after `after`, waiting up to wait_s for one."""
        if self.bridge is None:
            raise RemoteError("the Grok Bot bridge is not available")
        events = self.bridge.since(after, wait_s, consumer)
        with self._lock:
            driver = dict(self._driver)
        return {"events": events, "last_id": self.bridge.last_id, "driver": driver}

    def _note(self, name: str, ok: bool, note: str = "") -> None:
        with self._lock:
            self._last_action = {"action": name, "ok": ok, "note": note}
            self._status["last_action"] = dict(self._last_action)
        (log.info if ok else log.warning)("Remote action %s: %s", name, note or ("done" if ok else "failed"))

    def _run(self, app: Companion, name: str, p: dict[str, Any]) -> None:
        note = ""
        ok = True
        if name == "say":
            app.say_text(p["text"], p["interrupt"])
        elif name == "ask":
            app.handle_user_text(p["text"])
        elif name == "event":
            app.handle_scene_event({"text": p["text"]})
        elif name == "stop":
            app.cancel_turns()
            app.stop_speaking()
        elif name == "mute":
            app.set_muted(bool(p["muted"]), f"remote: {p.get('by') or 'api'}")
        elif name == "ptt":
            action = p["action"]
            if app.mic_settings.mode != "ptt":
                ok, note = False, f"push-to-talk needs the microphone mode 'ptt' (it is {app.mic_settings.mode!r})"
            else:
                if action == "toggle":
                    action = "stop" if app.input.ptt_active else "start"
                app.handle_ptt(action == "start")
        elif name == "pose":
            ok, note = app.pose_command(p["name"])
        elif name == "expression":
            allowed, why = app.tools_allowed()
            if not allowed:
                ok, note = False, why
            else:
                app.emotion.note_ai_expression()  # a chosen face: the words-to-face fallback stays out of this answer
                app.send(app.body_command("expression", name=p["name"], intensity=p["intensity"], blend=p["blend"],
                                          hold=p.get("hold")))
        else:  # gesture: the same resolution (and the same switches) as the AI's body tools
            commands, result = app.tool_commands("express", {"gesture": p["name"]})
            if not commands:
                ok, note = False, str(result.get("error") or "not possible")
            for command in commands:
                app.send(command)
        self._note(name + _brief(p), ok, note)


def _event_id(params: dict[str, Any]) -> int:
    value = params.get("id")
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise RemoteError("'id' must be the event id (a whole number)")
    try:
        number = int(str(value).strip())
    except ValueError:
        raise RemoteError("'id' must be the event id (a whole number)") from None
    if number < 1:
        raise RemoteError("'id' must be 1 or more")
    return number


def _brief(params: dict[str, Any]) -> str:
    shown = {k: (v if not isinstance(v, str) or len(v) <= 40 else v[:37] + "...") for k, v in params.items()}
    return " " + str(shown) if shown else ""
