# Grok Bot bridge (version 61, queue protocol version 71, optional)

AIBody has two ways to drive the AI character. Both stay in the app; you choose one in `config.json`:

| `ai.driver` | Who answers | Default |
|---|---|---|
| `direct` | the companion app's own AI (speech recognition -> Grok -> voice, or Grok Voice realtime), as up to version 60 | yes |
| `grok_bot` | an external agent ("the consumer", e.g. Grok Bot) through the local bridge queue; the direct method answers whatever the consumer does not answer in time | no, opt-in |

Nothing of the direct method was removed. Switching back is one key (`"ai": {"driver": "direct"}`) and a restart of
the app.

## What changes with `grok_bot`

- The app still listens (microphone, voice activity, speech recognition), still mutes on the mute words, still runs the
  pose commands and still speaks (text to speech, lip sync in VaM).
- What the user says (`user_said`) and the scene events (`scene_event`) go into the bridge queue. The consumer claims
  them, thinks, and writes the answer back for that event (speech and / or body actions).
- **No silence (version 71).** With `ai.bridge.fallback_direct` true (the default) an utterance that is not claimed or
  not answered in time is answered by this app itself through the normal direct path (xAI, the engines of the menu).
  A late reply for it is refused (409), so she never answers twice.
- The bridge is the remote control's HTTP API: **127.0.0.1 only**, token required. Without `remote.enabled` (or without
  a valid token) `grok_bot` falls back to `direct`, and the console says so.

## Switch it on

In `<VaM>/Saves/PluginData/AIBody/config.json` set

```json
"ai": { "driver": "grok_bot" },
"remote": { "enabled": true }
```

(keep the other keys) and restart AIBody Companion; it writes a token into `remote.token` on that start. The setup's
task **Grok Bot (optional)** and both of its sub-options are unchecked by default and not recommended: without a running
consumer the character would only speak through the fallback.

## Time limits (`config.json` `ai.bridge`)

All values are seconds unless noted; out-of-range values are clamped. They are read when the app starts.

| key | default | range | meaning |
|---|---|---|---|
| `fallback_direct` | `true` | true/false | answer unanswered utterances with the direct method (false = they only expire) |
| `claim_timeout_s` | 10 | 0.5-600 | a `user_said` event nobody claims (or reads) within this time is answered directly |
| `no_consumer_timeout_s` | 3 | 0-600 | the same, but used while **no consumer is connected** (no poll within `consumer_seen_s`, none waiting) |
| `answer_timeout_s` | 60 | 1-3600 | a claimed (or read) event without a reply within this time (from when it was queued) is answered directly; `extend` with `answer_timeout` moves it |
| `lease_s` | 30 | 1-3600 | default lease of a claim; a lease that runs out puts the event back to `pending` (claimed again, not lost) |
| `poll_timeout_max_s` | 60 | 1-300 | longest long-poll (`wait`) of `claim` and `events` |
| `consumer_seen_s` | 15 | 1-3600 | a consumer counts as connected this long after its last poll (and always while a long-poll waits) |
| `event_ttl_s` | 600 | 10-86400 | finished events are kept this long (for `GET /api/bridge/events` and late look-ups) |
| `max_events` | 200 | 10-10000 (count) | at most this many events are kept (finished ones are dropped first) |

Scene events (`scene_event`, `plugin`) are no question: they are never answered by the fallback, they expire after
`answer_timeout_s` if nobody takes them.

## Event

```json
{
  "id": 12, "type": "user_said", "text": "Wie geht's dir?", "source": "voice",
  "time": 1765390000.123, "age_s": 0.4,
  "state": "claimed", "needs_answer": true, "attempts": 1, "consumer": "grok-bot",
  "answer_in_s": 59.6, "lease_left_s": 30.0
}
```

- `type`: `user_said` (`source` `voice` or `typed`), `scene_event`, `plugin`. `time` is Unix seconds (wall clock).
- `state`: `pending` -> `claimed` -> `answered`, or `fallback` (this app answered it) / `expired` (nobody, no fallback).
- `claim_in_s` (pending, not yet read), `answer_in_s` (open), `lease_left_s` (claimed): seconds until that deadline.
  Deadlines are given relative to now because the app's clock is not wall time.
- `answered_by`, `note`: who finished it (`direct` for the fallback).

## The calls

Every call needs the header `Authorization: Bearer <remote.token>` (or `X-AIBody-Token`), and the `Host` header must be
`127.0.0.1:<port>` or `localhost:<port>` (default port 38438, `remote.http_port`). POST bodies are JSON objects
(`Content-Type: application/json`, at most 16 KB). Errors are `{"ok": false, "error": "..."}` with 400 (bad
parameters), 401 (token), 404 (unknown event / no bridge), 405 (wrong method), 409 (already answered, fallen back, or
claimed by another consumer), 503 (action queue full, retry).

| call | parameters | answer |
|---|---|---|
| `GET /api/bridge/status` | - | `driver` (`requested`, `active`, `note`, `fallback_direct`) and `bridge`: `protocol` (2), `depth` (= pending), `claimed`, `oldest_open_age_s`, `consumer_connected`, `consumer`, `polling`, `last_poll_age_s`, `last_id`, `kept`, `counts` (pushed / claimed / answered / fallback / expired / redelivered), `settings` |
| `POST /api/bridge/claim` | `consumer` (name), `wait` (long-poll seconds, capped by `poll_timeout_max_s`; 0 = return at once), `lease` (seconds, default `lease_s`), `max` (1-50, default 10), `types` (list, optional) | `events` (now `claimed` by you, oldest first; empty after `wait`), `last_id`, `driver` |
| `POST /api/bridge/extend` | `id`, `consumer`, `lease` (new lease from now), `answer_timeout` (optional: new answer deadline, seconds from now) | `event` |
| `POST /api/bridge/reply` | `id`, `consumer`, `text` (spoken, at most 1000 characters), `interrupt` (false), `expression` (name or `{"name", "intensity", "blend", "hold"}`), `gesture` (name), `pose` (pose command text, e.g. `Sit Down`), `actions` (list of up to 10 `{"action": "say"/"expression"/"gesture"/"pose"/"stop", "params": {...}}`), `done` (true; false = run the actions and keep the claim) | `event` (`answered`), `actions` (the order they run: pose, expression, gesture, `actions`, then `text`) |
| `POST /api/bridge/ack` | `id`, `consumer`, `result`: `done` (answered, nothing more to run), `skip` (answered on purpose without words), `release` (back to `pending` for another consumer), `fallback` (this app answers it now with the direct method) | `event` |
| `GET /api/bridge/events` | `after` (last id you have), `wait` (seconds), `consumer` (optional name) | version 61, unchanged: all events after `after` (any state), `last_id`, `driver` |

A reply is accepted once, from the consumer holding the lease (or for a `pending` event by anyone). Reply validation
(unknown expression / gesture, bad parameters) happens before anything runs; a refused reply changes nothing.

### Version 61 consumers (still supported)

`GET /api/bridge/events?after=N&wait=S` and answering with `POST /api/say` keep working: reading an event counts as
"a consumer is there" and lifts its claim deadline (the answer deadline still applies), and a `POST /api/say` without an
event id answers the oldest open `user_said` event, so the fallback does not speak a second answer.

## Example (curl)

```
H="Authorization: Bearer $AIBODY_REMOTE_TOKEN"; J="Content-Type: application/json"; U=http://127.0.0.1:38438

curl -s -H "$H" $U/api/bridge/status
# wait up to 30 s for the next utterance and hold it for 30 s
curl -s -H "$H" -H "$J" -d '{"consumer":"grok-bot","wait":30,"lease":30,"max":1}' $U/api/bridge/claim
# -> {"ok": true, "events": [{"id": 12, "type": "user_said", "text": "Wie geht's dir?", ...}], "last_id": 12, ...}
# still thinking: keep the lease and allow up to 90 s more for the answer
curl -s -H "$H" -H "$J" -d '{"consumer":"grok-bot","id":12,"lease":30,"answer_timeout":90}' $U/api/bridge/extend
# answer: a face, a pose command and the words
curl -s -H "$H" -H "$J" -d '{"consumer":"grok-bot","id":12,"expression":"happy","pose":"Sit Down","text":"Gut, danke!"}' $U/api/bridge/reply
# or: let AIBody answer this one itself
curl -s -H "$H" -H "$J" -d '{"consumer":"grok-bot","id":12,"result":"fallback"}' $U/api/bridge/ack
```

The other remote actions (`/api/say`, `/api/expression`, `/api/gesture`, `/api/pose`, `/api/stop`) still work on their
own, see [REMOTE.md](REMOTE.md); `GET /api/status` lists the character's expressions, gestures and pose commands and,
since version 71, the same `bridge` block as `/api/bridge/status`.

## Reference consumer

`tools/grok_bot_bridge_consumer.py` (Python 3, standard library only) claims one event at a time, keeps its lease alive
while a handler works, and replies or acks:

```
set AIBODY_REMOTE_TOKEN=...          (or pass --vam-root "D:\VaM" / --config <config.json>: it reads remote.token)
python tools/grok_bot_bridge_consumer.py --vam-root "D:\VaM" --echo                      (test: repeats what you said)
python tools/grok_bot_bridge_consumer.py --vam-root "D:\VaM" --handler-cmd "python brain.py"
```

The handler gets the event as JSON on stdin and prints the answer: plain text (spoken) or a JSON object with the reply
fields above. Empty output = `skip`; a failing or too slow handler (`--handler-timeout`, 45 s) = `ack fallback`, so
AIBody answers itself. The script never prints the token.

## Reachability

The HTTP API binds 127.0.0.1 only (not configurable) and checks the `Host` header, so a consumer has to run **on the
same computer** as AIBody Companion, or reach it through a tunnel that ends on that computer and keeps the port number
(e.g. `ssh -R 38438:127.0.0.1:38438 ...` from the VaM computer, then the consumer calls `http://127.0.0.1:38438` on the
other side). An agent that runs elsewhere (a cloud machine) cannot reach it without such a tunnel.

## Setup (opt-in)

The setup's task **Grok Bot (optional)** and its sub-options are unchecked; the default install is the direct method
only. When ticked by hand:

- **Install Grok Bot on this computer**: the setup reads the official release feed
  (`https://api2.cursor.sh/updates/api/download/stable/win32-x64-user/sand`, Arm64: `win32-arm64-user`), downloads the
  Setup `.exe` it names (only `https://downloads.cursor.com/...`), installs it silently per user (`/S`, no admin
  rights) and sets `ai.driver` `grok_bot` and `remote.enabled` `true`. The result is written to
  `<VaM>/Saves/PluginData/AIBody/logs/grok_bot_setup.log`. A failed download or install never fails the AIBody setup;
  the direct method then stays.
- **Grok's cloud only**: nothing more is installed and the direct method stays (it already uses Grok through the xAI API).

What no setup can do for you: sign in to Grok Bot, allow local execution on this computer, and run a consumer. Until
a consumer runs, the fallback answers (after `no_consumer_timeout_s`).

## Not decided yet (open in the backlog)

- Auto-configuration of Grok Bot beyond the two `config.json` keys.
- Installing Cursor (the editor) as well: not needed for Grok Bot; open until it is decided.
- A menu chooser for the driver in the plugin (today: `config.json` only).
