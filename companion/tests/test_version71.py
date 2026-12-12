"""Version 71: the Grok Bot bridge queue (claim / lease / reply / ack / extend / status) and the no-silence fallback
(an utterance nobody answers in time is answered by the direct method). Installer: the Grok Bot task stays opt-in."""
from __future__ import annotations

import http.client
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from aibody_companion import bridge, settings_file
from aibody_companion.remote import RemoteControl
from aibody_companion.remote import http_server as http_module
from tests.fakes import FakeClock, FakePlugin
from tests.test_e2e_simulation import Sim
from tests.test_version68 import code, compiled_files

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "c" * 24
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def queue(clock: FakeClock, **cfg) -> bridge.BridgeQueue:
    q = bridge.BridgeQueue(clock=clock)
    q.configure(cfg)
    return q


class QueueTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()

    def test_claim_then_reply_once(self):
        q = queue(self.clock)
        e = q.push("user_said", text="hi", source="voice")
        self.assertEqual((e["state"], e["needs_answer"]), ("pending", True))
        got = q.claim("a", lease_s=20)
        self.assertEqual([x["id"] for x in got], [e["id"]])
        self.assertEqual((got[0]["state"], got[0]["consumer"], got[0]["attempts"]), ("claimed", "a", 1))
        self.assertEqual(got[0]["lease_left_s"], 20.0)
        self.assertEqual(q.claim("b"), [], "a claimed event is not handed out twice")
        with self.assertRaises(bridge.BridgeError) as ctx:
            q.finish(e["id"], "b")
        self.assertEqual(ctx.exception.status, 409, "only the lease holder answers")
        self.assertEqual(q.finish(e["id"], "a")["state"], "answered")
        with self.assertRaises(bridge.BridgeError) as ctx:
            q.finish(e["id"], "a")
        self.assertEqual(ctx.exception.status, 409, "answered once")
        with self.assertRaises(bridge.BridgeError) as ctx:
            q.finish(999, "a")
        self.assertEqual(ctx.exception.status, 404)

    def test_lease_expiry_redelivers_instead_of_losing(self):
        q = queue(self.clock, claim_timeout_s=5, answer_timeout_s=100)
        e = q.push("user_said", text="hi")
        q.claim("a", lease_s=10)
        self.clock.advance(9.9)
        self.assertEqual(q.due(), [])
        self.assertEqual(q.claim("b"), [])
        self.clock.advance(0.2)
        self.assertEqual(q.due(), [], "lease over: back to pending, no fallback while the answer time runs")
        self.assertEqual(q.get(e["id"])["state"], "pending")
        again = q.claim("b")
        self.assertEqual((again[0]["consumer"], again[0]["attempts"]), ("b", 2))
        self.assertEqual(q.status()["counts"]["redelivered"], 1)
        with self.assertRaises(bridge.BridgeError):
            q.finish(e["id"], "a")  # the old holder lost it
        self.assertEqual(q.finish(e["id"], "b")["answered_by"], "b")

    def test_extend_keeps_the_claim_and_can_move_the_answer_deadline(self):
        q = queue(self.clock, answer_timeout_s=20)
        e = q.push("user_said", text="hi")
        q.claim("a", lease_s=5)
        for _ in range(6):
            self.clock.advance(4)
            q.extend(e["id"], "a", lease_s=5, answer_s=30)
            self.assertEqual(q.due(), [])
        self.assertEqual(q.get(e["id"])["state"], "claimed")

    def test_unclaimed_falls_back_after_claim_timeout(self):
        q = queue(self.clock, claim_timeout_s=4, no_consumer_timeout_s=600)
        q.since(0)  # a consumer was there (legacy read), so the claim time limit applies
        self.clock.advance(1)
        e = q.push("user_said", text="hello")
        self.clock.advance(3.9)
        self.assertEqual(q.due(), [])
        self.clock.advance(0.2)
        out = q.due()
        self.assertEqual([(x["id"], x["state"], x["answered_by"]) for x in out], [(e["id"], "fallback", "direct")])
        self.assertEqual(q.due(), [], "a fallback happens once")
        with self.assertRaises(bridge.BridgeError) as ctx:
            q.claim("late") or q.finish(e["id"], "late")
        self.assertEqual(ctx.exception.status, 409)

    def test_no_consumer_at_all_falls_back_fast(self):
        q = queue(self.clock, claim_timeout_s=60, no_consumer_timeout_s=2)
        q.push("user_said", text="anyone?")
        self.clock.advance(2.1)
        self.assertEqual(len(q.due()), 1)
        st = q.status()
        self.assertFalse(st["consumer_connected"])
        self.assertEqual(st["counts"]["fallback"], 1)

    def test_claimed_but_unanswered_falls_back_after_answer_timeout(self):
        q = queue(self.clock, answer_timeout_s=10, lease_s=3600)
        e = q.push("user_said", text="slow")
        q.claim("a")
        self.clock.advance(10.1)
        self.assertEqual([x["id"] for x in q.due()], [e["id"]])

    def test_fallback_off_expires_and_scene_events_never_speak(self):
        q = queue(self.clock, fallback_direct=False, no_consumer_timeout_s=1)
        q.push("user_said", text="x")
        q.push("scene_event", text="door")
        self.clock.advance(70)
        self.assertEqual(q.due(), [])
        self.assertEqual(q.status()["counts"]["expired"], 2)
        q2 = queue(self.clock, no_consumer_timeout_s=1)
        q2.push("scene_event", text="door")
        self.clock.advance(70)
        self.assertEqual(q2.due(), [], "scene events are no question: they expire")

    def test_ack_results(self):
        q = queue(self.clock)
        a, b, c, d = (q.push("user_said", text=t)["id"] for t in "abcd")
        q.claim("x", max_events=4)
        self.assertEqual(q.finish(a, "x", "skip")["note"], "skipped on purpose")
        self.assertEqual(q.finish(b, "x", "release")["state"], "pending")
        self.assertEqual(q.finish(c, "x", "fallback")["state"], "fallback")
        self.assertEqual(q.finish(d, "x", "done")["state"], "answered")
        with self.assertRaises(bridge.BridgeError):
            q.finish(b, "x", "bogus")
        self.assertEqual([e["id"] for e in q.claim("y")], [b])

    def test_long_poll_claim_wakes_up(self):
        q = bridge.BridgeQueue()
        threading.Timer(0.1, lambda: q.push("user_said", text="now")).start()
        t = time.monotonic()
        got = q.claim("a", wait_s=3)
        self.assertEqual([e["text"] for e in got], ["now"])
        self.assertLess(time.monotonic() - t, 2.5)

    def test_poll_cap_and_status_while_polling(self):
        q = queue(self.clock, poll_timeout_max_s=1)
        t = time.monotonic()
        seen = {}
        threading.Timer(0.2, lambda: seen.update(q.status())).start()
        self.assertEqual(q.claim("a", wait_s=50), [])
        self.assertLess(time.monotonic() - t, 3, "wait capped by poll_timeout_max_s")
        self.assertTrue(seen["consumer_connected"])
        self.assertEqual(seen["polling"], 1)

    def test_ttl_and_max_events_prune_finished_first(self):
        q = queue(self.clock, event_ttl_s=10, max_events=10)
        first = q.push("user_said", text="old")["id"]
        q.claim("a")
        q.finish(first, "a")
        self.clock.advance(11)
        q.due()
        with self.assertRaises(bridge.BridgeError):
            q.get(first)
        for i in range(15):
            q.push("scene_event", text=str(i))
        self.assertEqual(q.status()["kept"], 10)

    def test_settings_from_config_clamp_and_defaults(self):
        s = bridge.BridgeSettings.from_config({"claim_timeout_s": "0", "answer_timeout_s": 99999, "lease_s": "x",
                                               "fallback_direct": "false", "max_events": 5.4})
        self.assertEqual(s.claim_timeout_s, 0.5)
        self.assertEqual(s.answer_timeout_s, 3600.0)
        self.assertEqual(s.lease_s, 30.0)
        self.assertFalse(s.fallback_direct)
        self.assertEqual(s.max_events, 10)
        self.assertTrue(bridge.BridgeSettings.from_config(None).fallback_direct)

    def test_config_defaults_match_the_limits(self):
        section = settings_file.DEFAULTS["ai"]["bridge"]
        self.assertIs(section["fallback_direct"], True)
        for name, (default, lo, hi) in bridge.LIMITS.items():
            self.assertEqual(section[name], default, name)
            self.assertEqual(settings_file.RANGES[("ai", "bridge", name)], (lo, hi), name)


class CompanionBridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = FakeClock()
        self.sim = Sim(self.tmp.name, self.clock, mode="chain")
        self.app = self.sim.start_app()
        self.plugin = FakePlugin(Path(self.tmp.name), self.clock, mode="chain")
        self.plugin.start()
        self.sim.run(self.plugin, 3)
        http_module.WRONG_TOKEN_DELAY_S = 0.0
        self.app.engine_set.ai["driver"] = "grok_bot"
        self.remote = RemoteControl({"enabled": True, "http_port": 0, "osc_port": 0, "token": TOKEN})
        self.remote.start()
        self.addCleanup(self.remote.stop)
        self.remote.bridge = self.app.bridge
        self.app.remote = self.remote
        self.conn = http.client.HTTPConnection("127.0.0.1", self.remote.http_bound_port, timeout=10)
        self.addCleanup(self.conn.close)

    def bridge_cfg(self, **values):
        self.app.engine_set.ai["bridge"] = {**settings_file.DEFAULTS["ai"]["bridge"], **values}
        self.sim.run(self.plugin, 0.1)

    def call(self, method, path, body=None):
        headers = dict(AUTH)
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        self.conn.request(method, path, data, headers)
        response = self.conn.getresponse()
        return response.status, json.loads(response.read())

    def spoken(self):
        return [s["text"] for s in self.sim.sent(self.plugin, "speak")]

    def test_no_consumer_means_the_direct_method_answers(self):
        self.bridge_cfg(no_consumer_timeout_s=3)
        self.app.handle_user_text("Hello there")
        self.sim.run(self.plugin, 2)
        self.assertEqual(self.spoken(), [], "waits for a consumer first")
        self.sim.run(self.plugin, 2)
        self.assertTrue(self.spoken(), "never silent: the app's own AI (echo) answered")
        self.assertEqual(self.app.bridge.status()["counts"]["fallback"], 1)

    def test_answer_timeout_falls_back_to_direct(self):
        self.bridge_cfg(answer_timeout_s=5, lease_s=600)
        status, _ = self.call("GET", "/api/bridge/status")  # a consumer is there
        self.app.handle_user_text("Are you there?")
        self.sim.run(self.plugin, 0.2)
        status, data = self.call("POST", "/api/bridge/claim", {"consumer": "gb", "wait": 0})
        self.assertEqual([e["text"] for e in data["events"]], ["Are you there?"])
        self.sim.run(self.plugin, 4)
        self.assertEqual(self.spoken(), [])
        self.sim.run(self.plugin, 2)
        self.assertTrue(self.spoken(), "answered directly after answer_timeout_s")
        status, data = self.call("POST", "/api/bridge/reply", {"consumer": "gb", "id": data["events"][0]["id"],
                                                               "text": "too late"})
        self.assertEqual(status, 409)
        self.sim.run(self.plugin, 1)
        self.assertNotIn("too late", self.spoken(), "no second answer")

    def test_full_protocol_over_http(self):
        self.bridge_cfg(claim_timeout_s=30)
        st, data = self.call("GET", "/api/bridge/status")
        self.assertEqual(st, 200)
        self.assertEqual(data["bridge"]["protocol"], 2)
        self.assertEqual(data["driver"]["active"], "grok_bot")
        self.app.handle_user_text("Tell me a joke")
        self.sim.run(self.plugin, 0.2)
        st, data = self.call("POST", "/api/bridge/claim", {"consumer": "gb", "wait": 1, "lease": 20, "max": 5})
        self.assertEqual(st, 200)
        event = data["events"][0]
        self.assertEqual((event["type"], event["state"], event["consumer"]), ("user_said", "claimed", "gb"))
        st, data = self.call("POST", "/api/bridge/extend", {"consumer": "gb", "id": event["id"], "lease": 40})
        self.assertEqual((st, data["event"]["lease_left_s"]), (200, 40.0))
        st, data = self.call("POST", "/api/bridge/reply", {"consumer": "other", "id": event["id"], "text": "x"})
        self.assertEqual(st, 409)
        st, data = self.call("POST", "/api/bridge/reply", {"consumer": "gb", "id": event["id"], "text": "Why not.",
                                                           "actions": [{"action": "stop"}]})
        self.assertEqual((st, data["event"]["state"], data["actions"]), (200, "answered", ["stop", "say"]))
        self.sim.run(self.plugin, 2)
        self.assertEqual(self.spoken(), ["Why not."])
        st, data = self.call("GET", "/api/bridge/status")
        self.assertEqual((data["bridge"]["depth"], data["bridge"]["counts"]["answered"]), (0, 1))
        self.assertTrue(data["bridge"]["consumer_connected"])
        self.assertEqual(data["bridge"]["consumer"], "gb")
        self.sim.run(self.plugin, 60)
        self.assertEqual(self.spoken(), ["Why not."], "no fallback for an answered event")

    def test_ack_fallback_lets_the_app_answer_now(self):
        self.app.handle_user_text("Ping")
        self.sim.run(self.plugin, 0.2)
        _, data = self.call("POST", "/api/bridge/claim", {"consumer": "gb"})
        st, data = self.call("POST", "/api/bridge/ack", {"consumer": "gb", "id": data["events"][0]["id"],
                                                         "result": "fallback"})
        self.assertEqual((st, data["event"]["state"]), (200, "fallback"))
        self.sim.run(self.plugin, 1)
        self.assertTrue(self.spoken())

    def test_bad_requests(self):
        for path, body, status in (("/api/bridge/reply", {"text": "x"}, 400),
                                   ("/api/bridge/reply", {"id": 77, "text": "x"}, 404),
                                   ("/api/bridge/ack", {"id": 1, "result": "nope"}, 400),
                                   ("/api/bridge/reply", {"id": 1, "actions": [{"action": "ask"}]}, 400),
                                   ("/api/bridge/claim", {"wait": "soon"}, 400)):
            st, data = self.call("POST", path, body)
            self.assertEqual(st, status, (path, body, data))
            self.assertFalse(data["ok"])
        self.conn.request("POST", "/api/bridge/claim", "{}", {"Content-Type": "application/json"})
        response = self.conn.getresponse()
        response.read()
        self.assertEqual(response.status, 401, "token required")
        st, _ = self.call("GET", "/api/bridge/claim")
        self.assertEqual(st, 405)

    def test_version61_consumer_still_works_without_double_answers(self):
        """GET /api/bridge/events + POST /api/say (no event id): unchanged, and the fallback does not speak twice."""
        self.bridge_cfg(answer_timeout_s=5)
        self.app.handle_user_text("Old style")
        self.sim.run(self.plugin, 0.2)
        st, data = self.call("GET", "/api/bridge/events?after=0&wait=0")
        self.assertEqual((st, data["events"][0]["text"], data["events"][0]["type"]), (200, "Old style", "user_said"))
        self.assertIn("time", data["events"][0])
        st, _ = self.call("POST", "/api/say", {"text": "Old answer."})
        self.assertEqual(st, 200)
        self.sim.run(self.plugin, 10)
        self.assertEqual(self.spoken(), ["Old answer."])
        self.assertEqual(self.app.bridge.status()["counts"]["fallback"], 0)


class ConsumerScriptTests(unittest.TestCase):
    def test_reference_consumer_claims_and_replies(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        q = bridge.BridgeQueue()
        remote = RemoteControl({"enabled": True, "http_port": 0, "osc_port": 0, "token": TOKEN})
        remote.start()
        self.addCleanup(remote.stop)
        remote.bridge = q
        q.push("user_said", text="Hallo")
        config = Path(tmp.name) / "config.json"
        config.write_text(json.dumps({"remote": {"token": TOKEN}}), encoding="utf-8")
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "grok_bot_bridge_consumer.py"), "--url",
                               f"http://127.0.0.1:{remote.http_bound_port}", "--config", str(config), "--echo",
                               "--once", "--wait", "2"], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn(TOKEN, done.stdout + done.stderr, "the token is never printed")
        self.assertEqual(q.get(1)["state"], "answered")
        name, params, source = remote._queue.get_nowait()
        self.assertEqual((name, params["text"], source), ("say", "Du hast gesagt: Hallo", "bridge"))

    def test_no_hardcoded_token(self):
        text = (ROOT / "tools" / "grok_bot_bridge_consumer.py").read_text(encoding="utf-8")
        self.assertIn("AIBODY_REMOTE_TOKEN", text)
        self.assertIsNone(re.search(r"(xai-|Bearer [A-Za-z0-9]{16,})", text))


class ReleaseV71Tests(unittest.TestCase):
    def test_version_71_is_history(self):
        notes = (ROOT / "docs" / "RELEASE_NOTES_V71.md").read_text(encoding="utf-8")
        for needle in ("Release notes of version 71", "No-silence fallback", "T129"):
            self.assertIn(needle, notes)

    def test_grok_bot_installer_tasks_are_unchecked(self):
        iss = (ROOT / "packaging/companion/AIBodyCompanion.iss").read_text(encoding="utf-8")
        for name in ('"grokbot"', '"grokbot\\local"', '"grokbot\\cloud"'):
            line = next(l for l in iss.splitlines() if l.startswith(f"Name: {name};"))
            self.assertRegex(line, r"Flags: [^;]*\bunchecked\b", name)

    def test_docs_describe_the_protocol(self):
        doc = (ROOT / "docs" / "GROK_BOT_BRIDGE.md").read_text(encoding="utf-8")
        for needle in ("/api/bridge/claim", "/api/bridge/reply", "/api/bridge/ack", "/api/bridge/extend",
                       "/api/bridge/status", "claim_timeout_s", "answer_timeout_s", "no_consumer_timeout_s",
                       "fallback_direct", "grok_bot_bridge_consumer.py"):
            self.assertIn(needle, doc)

    def test_no_enum_and_no_plugin_change_needed(self):
        for f in compiled_files():
            self.assertIsNone(re.search(r"\benum\s+[A-Za-z_]", code(f.read_text(encoding="utf-8"))), f.name)


if __name__ == "__main__":
    unittest.main()
