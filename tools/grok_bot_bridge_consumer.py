#!/usr/bin/env python3
"""Reference consumer of the AIBody Grok Bot bridge queue (version 71), standard library only.

It long-polls ``POST /api/bridge/claim``, hands each claimed event to a handler, keeps the lease alive while the
handler works (``POST /api/bridge/extend``) and writes the result back (``POST /api/bridge/reply`` or
``/api/bridge/ack``). See docs/GROK_BOT_BRIDGE.md for the protocol.

The handler (``--handler-cmd``) is any program: it gets the event as JSON on stdin and prints the answer on stdout,
either plain text (spoken) or a JSON object with the reply fields (``text``, ``expression``, ``gesture``, ``pose``,
``actions``, ``interrupt``). Empty output = "skip" (answered on purpose without words). A handler that fails or
prints nothing usable within ``--handler-timeout`` seconds -> ``ack result=fallback``: AIBody answers that event itself
(direct method), so the character does not stay silent. ``--echo`` is a built-in handler for testing.

The token: ``AIBODY_REMOTE_TOKEN`` (environment) or ``remote.token`` of config.json (``--config <path>`` or
``--vam-root <VaM folder>``). It is never printed and never written anywhere by this script.

    python tools/grok_bot_bridge_consumer.py --vam-root "D:\\VaM" --echo
    python tools/grok_bot_bridge_consumer.py --vam-root "D:\\VaM" --handler-cmd "python my_brain.py"

The companion's HTTP API listens on 127.0.0.1 only: run this on the same computer as AIBody Companion (or through a
tunnel that keeps the local port number, because the server checks the Host header).
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

CONFIG_SUBPATH = Path("Saves") / "PluginData" / "AIBody" / "config.json"


def log(message: str, **fields: Any) -> None:
    line = {"t": time.strftime("%H:%M:%S"), "msg": message, **fields}
    print(json.dumps(line, ensure_ascii=False), flush=True)


def read_token(config: Path | None) -> str:
    token = os.environ.get("AIBODY_REMOTE_TOKEN", "").strip()
    if token:
        return token
    if config is None:
        raise SystemExit("no token: set AIBODY_REMOTE_TOKEN or pass --config / --vam-root")
    try:
        data = json.loads(config.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise SystemExit(f"cannot read {config}: {e.__class__.__name__}") from None
    token = str(((data.get("remote") or {}).get("token")) or "").strip()
    if len(token) < 16:
        raise SystemExit(f"{config} has no remote.token (set remote.enabled true and start AIBody Companion once)")
    return token


class Bridge:
    def __init__(self, base_url: str, token: str, consumer: str):
        self.base = base_url.rstrip("/")
        self._token = token
        self.consumer = consumer

    def call(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 10.0) -> tuple[int, dict]:
        data = None
        headers = {"Authorization": f"Bearer {self._token}"}
        if body is not None:
            data = json.dumps({"consumer": self.consumer, **body}).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read() or b"{}")
            except ValueError:
                payload = {}
            return e.code, payload
        except (urllib.error.URLError, OSError) as e:  # companion not running, timeout
            return 0, {"error": e.__class__.__name__}


def echo_handler(event: dict[str, Any]) -> str:
    return f"Du hast gesagt: {event.get('text', '')}"


def command_handler(cmd: str, event: dict[str, Any], timeout: float) -> str | None:
    """stdout of the handler program, or None if it failed / timed out."""
    try:
        done = subprocess.run(shlex.split(cmd, posix=os.name != "nt"), input=json.dumps(event, ensure_ascii=False),
                              capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        log("handler failed", id=event.get("id"), error=e.__class__.__name__)
        return None
    if done.returncode != 0:
        log("handler failed", id=event.get("id"), exit_code=done.returncode)
        return None
    return done.stdout.strip()


def to_reply(output: str) -> dict[str, Any] | None:
    """Handler output -> reply fields; None = skip (nothing to say)."""
    if not output:
        return None
    if output.startswith("{"):
        try:
            data = json.loads(output)
        except ValueError:
            data = None
        if isinstance(data, dict):
            keep = ("text", "interrupt", "expression", "gesture", "pose", "actions")
            return {k: data[k] for k in keep if k in data}
    return {"text": output[:1000]}


def handle(bridge: Bridge, event: dict[str, Any], args: argparse.Namespace) -> None:
    event_id = event["id"]
    stop = threading.Event()

    def keep_lease() -> None:  # the lease must not run out while the handler thinks
        while not stop.wait(max(1.0, args.lease / 3)):
            bridge.call("POST", "/api/bridge/extend", {"id": event_id, "lease": args.lease})

    keeper = threading.Thread(target=keep_lease, daemon=True)
    keeper.start()
    try:
        if event.get("type") != "user_said":
            output: str | None = "" if not args.handler_cmd else command_handler(args.handler_cmd, event, args.handler_timeout)
        elif args.echo:
            output = echo_handler(event)
        else:
            output = command_handler(args.handler_cmd, event, args.handler_timeout)
    finally:
        stop.set()
    if output is None:
        status, data = bridge.call("POST", "/api/bridge/ack", {"id": event_id, "result": "fallback"})
        log("handler gave nothing: AIBody answers itself", id=event_id, status=status)
        return
    reply = to_reply(output)
    if reply is None:
        status, data = bridge.call("POST", "/api/bridge/ack", {"id": event_id, "result": "skip"})
        log("skipped", id=event_id, status=status)
        return
    status, data = bridge.call("POST", "/api/bridge/reply", {"id": event_id, **reply})
    log("replied" if status == 200 else "reply refused", id=event_id, status=status, error=data.get("error"))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default="http://127.0.0.1:38438", help="the companion's HTTP API (remote.http_port)")
    p.add_argument("--config", type=Path, help="path of AIBody's config.json (remote.token)")
    p.add_argument("--vam-root", type=Path, help="VaM folder; config.json is Saves/PluginData/AIBody/config.json")
    p.add_argument("--consumer", default="grok-bot", help="name shown in /api/bridge/status")
    p.add_argument("--wait", type=float, default=30.0, help="long-poll seconds per claim (capped by poll_timeout_max_s)")
    p.add_argument("--lease", type=float, default=30.0, help="lease seconds per claimed event (renewed while working)")
    p.add_argument("--handler-cmd", help="program that answers one event (JSON on stdin, answer on stdout)")
    p.add_argument("--handler-timeout", type=float, default=45.0, help="seconds before the handler counts as failed")
    p.add_argument("--echo", action="store_true", help="built-in test handler: repeats what the user said")
    p.add_argument("--once", action="store_true", help="one claim round, then exit")
    args = p.parse_args(argv)
    if not args.echo and not args.handler_cmd:
        p.error("choose --echo or --handler-cmd")
    config = args.config or (args.vam_root / CONFIG_SUBPATH if args.vam_root else None)
    bridge = Bridge(args.url, read_token(config), args.consumer)
    status, data = bridge.call("GET", "/api/bridge/status")
    if status != 200:
        log("bridge not reachable", status=status, error=data.get("error"))
        return 1
    log("connected", driver=data.get("driver"), depth=data.get("bridge", {}).get("depth"))
    while True:
        status, data = bridge.call("POST", "/api/bridge/claim", {"wait": args.wait, "lease": args.lease, "max": 1},
                                   timeout=args.wait + 15)
        if status != 200:
            log("claim failed", status=status, error=data.get("error"))
            time.sleep(2.0)
        for event in data.get("events") or []:
            log("claimed", id=event.get("id"), type=event.get("type"), text=event.get("text"))
            handle(bridge, event, args)
        if args.once:
            return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
