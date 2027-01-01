"""Version 75 (SOP-42 bridge watchdog, SOP-43 pose persistence): companion resilience, --watchdog supervisor, backlog
expiry and log throttling, plugin "Companion not responding", full pose paths, recursive Saves/Person/Pose scan,
poses.folders, MaxPoseChars 512, two Add Pose buttons, installer task "Autostart with watchdog"."""
from __future__ import annotations

import json
import logging
import socket
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from aibody_companion import __version__, orchestrator, pose_commands, settings_file, winapp
from aibody_companion.orchestrator import Companion
from aibody_companion.remote import RemoteControl
from aibody_companion.transport.socket_transport import SocketTransport

ROOT = Path(__file__).resolve().parents[2]


def src(name: str) -> str:
    return (ROOT / "src" / "AIBody" / name).read_text(encoding="utf-8")


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class Version75(unittest.TestCase):
    @unittest.skip("superseded in version 76: version bump, see test_version76")
    def test_version_75_everywhere(self):
        self.assertEqual(__version__, "75")
        self.assertIn('PluginVersion = "75"', src("AIBody.cs"))
        self.assertIn('version = "75"', (ROOT / "companion" / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((ROOT / "packaging" / "AIBody.json").read_text(encoding="utf-8"))["version"], 75)
        self.assertIn("d0n.AIBody.75:", (ROOT / "examples" / "scenes" / "AI-Buddy.json").read_text(encoding="utf-8"))
        self.assertIn("Status: version 75, package", (ROOT / "README.md").read_text(encoding="utf-8"))
        notes = (ROOT / "docs" / "RELEASE_NOTES_NEXT.md").read_text(encoding="utf-8")
        for s in ("Release notes of version 75", "--watchdog", "Companion not responding", "poses.folders", "Saves/Person/Pose"):
            self.assertIn(s, notes)
        self.assertIn("## T133", (ROOT / "docs" / "TEST_PROTOCOL.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "RELEASE_NOTES_V74.md").exists())


class BacklogTests(unittest.TestCase):
    def stub(self, clock):
        return SimpleNamespace(_clock=clock, _unstarted={}, gate=SimpleNamespace(is_speaking=False),
                               _last_backlog_log=-1e9, _backlog_log_every=orchestrator.BACKLOG_LOG_EVERY_S,
                               _last_held_log=-1e9, _held_unlogged=0, _last_alive=-1e9,
                               cfg=SimpleNamespace(vam_root=None),
                               _expire_backlog=lambda: None)

    def test_stale_clips_expire_after_60_s(self):
        clock = Clock()
        s = self.stub(clock)
        s._unstarted = {"a": clock.t - 61, "b": clock.t - 10}
        self.assertEqual(Companion._expire_backlog(s), 1)
        self.assertEqual(list(s._unstarted), ["b"])
        self.assertEqual(orchestrator.BACKLOG_EXPIRE_S, 60.0)

    def test_backlog_warning_backs_off(self):
        clock = Clock()
        s = self.stub(clock)
        s._backlog_stalled = lambda: True
        s._oldest_unstarted = lambda: 5.0
        s._unstarted = {"a": clock.t}
        logged = []
        with self.assertLogs(orchestrator.log, logging.WARNING) as cm:
            for _ in range(200):   # 200 x 5 s = 1000 s while the plugin is away
                Companion._log_backlog(s)
                clock.t += 5
            logged = [r for r in cm.records if "Speech backlog" in r.getMessage()]
        self.assertLess(len(logged), 12)   # 10 s steps would be 100 lines
        self.assertEqual(s._backlog_log_every, orchestrator.BACKLOG_LOG_MAX_EVERY_S)
        s._backlog_stalled = lambda: False
        Companion._log_backlog(s)
        self.assertEqual(s._backlog_log_every, orchestrator.BACKLOG_LOG_EVERY_S)

    def test_utterance_held_throttled(self):
        clock = Clock()
        s = self.stub(clock)
        with self.assertLogs(orchestrator.log, logging.INFO) as cm:
            for _ in range(30):
                Companion._log_held(s)
                clock.t += 10
        held = [r for r in cm.records if "Utterance held" in r.getMessage()]
        self.assertEqual(len(held), 5)   # 300 s / 60 s

    def test_alive_file_every_5_s(self):
        with tempfile.TemporaryDirectory() as d:
            clock = Clock()
            s = self.stub(clock)
            s.cfg = SimpleNamespace(vam_root=d)
            Companion._write_alive(s)
            path = Path(d) / "Saves" / "PluginData" / "AIBody" / "logs" / "companion.alive"
            self.assertTrue(path.exists())
            self.assertIn("pid=", path.read_text(encoding="utf-8"))
            first = s._last_alive
            clock.t += 2
            Companion._write_alive(s)
            self.assertEqual(s._last_alive, first)
            clock.t += 4
            Companion._write_alive(s)
            self.assertEqual(s._last_alive, clock.t)

    def test_held_log_used_in_handle_utterance(self):
        code = (ROOT / "companion" / "aibody_companion" / "orchestrator.py").read_text(encoding="utf-8")
        self.assertIn("self._log_held()", code)
        self.assertIn("self._write_alive()", code)


class HttpWatchdogTests(unittest.TestCase):
    def test_dead_http_thread_is_restarted_with_backoff(self):
        remote = RemoteControl({"enabled": True, "http_port": 0, "token": "x" * 24})
        remote.start()
        try:
            http = remote._http
            self.assertTrue(http.alive)
            port = http.port
            http._server.shutdown()   # the serve thread ends "unexpectedly"
            http._thread.join(timeout=3)
            self.assertFalse(http.alive)
            self.assertTrue(remote.check_http(100.0))
            self.assertTrue(http.alive)
            self.assertEqual(http.port, port)
            with socket.create_connection(("127.0.0.1", port), timeout=2):
                pass
            self.assertFalse(remote.check_http(100.5))   # alive: nothing to do
        finally:
            remote.stop()
        self.assertFalse(remote.check_http(200.0))   # stopped on purpose: no restart


class SocketWatchdogTests(unittest.TestCase):
    def test_dead_receiver_thread_rebinds(self):
        t = SocketTransport(port=0)
        t.start()
        try:
            port = t.port
            t._running = False
            t._thread.join(timeout=2)
            t._running = True
            self.assertTrue(t.check_alive())
            self.assertTrue(t._thread.is_alive())
            self.assertEqual(t.port, port)
            self.assertEqual(t.rebinds, 1)
            self.assertFalse(t.check_alive())
        finally:
            t.stop()


class FakeProc:
    def __init__(self, code=None):
        self.code = code
        self.killed = False

    def poll(self):
        return self.code

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return self.code


class WatchdogTests(unittest.TestCase):
    def make(self, d, procs, port=0, probe=lambda p: True):
        clock = Clock(0.0)
        spawned = []

        def spawn():
            p = procs.pop(0) if procs else FakeProc()
            spawned.append(p)
            return p
        sup = winapp.Supervisor(d, spawn, clock=clock, wall=lambda: 1_000_000.0 + clock.t, probe=probe,
                                port=lambda r: port)
        return sup, clock, spawned

    def test_crash_loop_guard(self):
        g = winapp.CrashLoopGuard()
        self.assertTrue(all(g.allow(float(i)) for i in range(5)))
        self.assertFalse(g.allow(10.0))
        self.assertTrue(g.allow(70.0))

    def test_restart_on_nonzero_exit_with_crash_report_and_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            logs = winapp.logs_folder(d)
            logs.mkdir(parents=True)
            (logs / "companion.log").write_text("\n".join(f"line {i}" for i in range(80)), encoding="utf-8")
            sup, clock, spawned = self.make(d, [FakeProc(1) for _ in range(10)])
            self.assertEqual(sup.step(), "started")
            results = []
            for _ in range(6):
                clock.t += 1
                results.append(sup.step())
            self.assertEqual(results[:5], ["restarted"] * 5)
            self.assertEqual(results[5], "cooldown")
            clock.t += 100
            self.assertEqual(sup.step(), "cooldown")
            clock.t += winapp.COOLDOWN_S
            self.assertEqual(sup.step(), "started")
            report = sorted(logs.glob("crash-*.log"))[0].read_text(encoding="utf-8")
            self.assertIn("exit code: 1", report)
            self.assertIn("line 79", report)
            self.assertNotIn("line 29\n", report)

    def test_exit_code_0_ends_the_watchdog(self):
        with tempfile.TemporaryDirectory() as d:
            sup, clock, spawned = self.make(d, [FakeProc(0)])
            sup.step()
            self.assertEqual(sup.step(), "done")

    def test_stale_alive_file_and_probe_and_marker(self):
        with tempfile.TemporaryDirectory() as d:
            logs = winapp.logs_folder(d)
            logs.mkdir(parents=True)
            alive = logs / "companion.alive"
            alive.write_text("x", encoding="utf-8")
            sup, clock, spawned = self.make(d, [])
            sup.step()
            clock.t = 10
            self.assertEqual(sup.step(), "ok")   # grace period
            clock.t = 100
            import os
            os.utime(alive, (1_000_000 + 95, 1_000_000 + 95))
            self.assertEqual(sup.step(), "ok")
            os.utime(alive, (1_000_000 + 50, 1_000_000 + 50))
            self.assertEqual(sup.step(), "restarted")
            self.assertTrue(spawned[0].killed)
            # restart_request marker from the plugin outbox
            out = Path(d) / "Saves" / "PluginData" / "AIBody" / "default" / "outbox"
            out.mkdir(parents=True)
            (out / "evt1.json").write_text('{"type": "restart_request"}', encoding="utf-8")
            self.assertEqual(sup.step(), "restarted")
            self.assertFalse((out / "evt1.json").exists())
        with tempfile.TemporaryDirectory() as d:
            sup, clock, spawned = self.make(d, [], port=38438, probe=lambda p: False)
            sup.step()
            clock.t = 100
            self.assertEqual([sup.step() for _ in range(3)], ["ok", "ok", "restarted"])

    def test_remote_port_reads_only_enabled(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "Saves" / "PluginData" / "AIBody"
            cfg.mkdir(parents=True)
            (cfg / "config.json").write_text(json.dumps({"remote": {"enabled": False, "http_port": 1234}}), encoding="utf-8")
            self.assertEqual(winapp.remote_port(d), 0)
            (cfg / "config.json").write_text(json.dumps({"remote": {"enabled": True, "http_port": 1234}}), encoding="utf-8")
            self.assertEqual(winapp.remote_port(d), 1234)

    def test_run_with_restarts(self):
        calls = []

        def fn():
            calls.append(1)
            if len(calls) < 3:
                raise RuntimeError("boom")
            return 0
        self.assertEqual(winapp.run_with_restarts(fn, sleep=lambda s: None), 0)
        self.assertEqual(len(calls), 3)

        def always():
            raise RuntimeError("boom")
        self.assertEqual(winapp.run_with_restarts(always, clock=lambda: 0.0, sleep=lambda s: None), 1)
        with self.assertRaises(SystemExit):
            winapp.run_with_restarts(lambda: (_ for _ in ()).throw(SystemExit(0)), sleep=lambda s: None)

    def test_crash_logging_and_cli(self):
        with tempfile.TemporaryDirectory() as d:
            old = winapp._crash_stream
            import threading
            hook = threading.excepthook
            try:
                winapp._crash_stream = None
                self.assertTrue(winapp.install_crash_logging(Path(d)))
                self.assertTrue((Path(d) / "crash.log").exists())
            finally:
                import faulthandler
                faulthandler.disable()
                if winapp._crash_stream is not None:
                    winapp._crash_stream.close()
                winapp._crash_stream = old
                threading.excepthook = hook
        code = (ROOT / "companion" / "aibody_companion" / "winapp.py").read_text(encoding="utf-8")
        self.assertIn('"--watchdog"', code)
        self.assertIn("run_with_restarts(lambda: cli.main(", code)

    def test_installer_task_opt_in_and_grokbot_unchecked(self):
        raw = (ROOT / "packaging" / "companion" / "AIBodyCompanion.iss").read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))   # CRLF only
        iss = raw.decode("utf-8")
        self.assertIn('Name: "watchdogautostart"; Description: "Autostart with watchdog', iss)
        line = [l for l in iss.splitlines() if l.startswith('Name: "watchdogautostart"')][0]
        self.assertIn("Flags: unchecked", line)
        self.assertIn('ValueData: """{app}\\AIBody Companion.exe"" --watchdog"; Tasks: watchdogautostart', iss)
        self.assertIn("Root: HKCU", iss)
        for l in iss.splitlines():
            if l.startswith('Name: "grokbot'):
                self.assertIn("unchecked", l)


class PluginTests(unittest.TestCase):
    def test_not_responding_hint_and_restart_request(self):
        code = src("AppLink.cs")
        self.assertIn("NotRespondingAfter = 15f", code)
        self.assertIn("Companion not responding", code)
        self.assertIn('Protocol.NewEvent("restart_request")', code)
        self.assertIn("_file.Send(evt)", code)
        self.assertIn('"Request Companion restart"', code)

    @unittest.skip("superseded in version 76: one Add Pose button with VaM's native browser shortcuts, no poses.folders; see test_version76")
    def test_full_pose_path_persisted(self):
        body = src("Body.cs")
        self.assertIn("_addPosePose = path;", body)
        self.assertNotIn("_addPosePose = name ?? path;", body)
        self.assertIn("Pose command updated (overwritten)", body)
        self.assertIn('page.Button("Add Pose (Custom)", StartAddPoseCustom);', body)
        self.assertIn('page.Button("Add Pose (Saves)", StartAddPoseSaves);', body)
        self.assertIn('PoseBrowseFolderSaves = "Saves/Person/Pose"', body)
        self.assertIn('poses["folders"]', body)

    @unittest.skip("superseded in version 76: the recursive pose scan is gone (top level of the Custom pose folders only); see test_version76")
    def test_recursive_saves_scan_and_missing_path_warning(self):
        pc = src("PoseController.cs")
        self.assertIn('"Saves/Person/Pose" }', pc)
        self.assertIn("FileManagerSecure.GetDirectories(norm)", pc)
        self.assertIn("MaxScanDepth = 4", pc)
        self.assertIn("MaxScanFolders = 200", pc)
        self.assertIn("the saved pose path was not found or is unreadable", pc)
        self.assertIn("PoseKeyFor(path, _poseFiles)", pc)

    def test_max_pose_chars(self):
        self.assertIn("MaxPoseChars = 512", src("PoseVocabulary.cs"))
        self.assertEqual(pose_commands.MAX_POSE_CHARS, 512)
        long_path = "Author.Some_Long_Package_Name.12:/Custom/Atom/Person/Pose/" + "x" * 300 + ".vap"
        entries, errors = pose_commands.validate_entries([{"command": "long pose", "pose": long_path}])
        self.assertEqual(errors, [])
        self.assertEqual(entries[0]["pose"], long_path)


class PoseFoldersConfigTests(unittest.TestCase):
    @unittest.skip("superseded in version 76: poses.folders is ignored (legacy); see test_version76")
    def test_validate_pose_folders(self):
        folders, errors = settings_file.validate_pose_folders(
            ["Saves/Person/Pose/don", "saves/person/pose/don", "C:/x", "../up", "", "Custom\\Atom\\Person\\Pose\\mine"])
        self.assertEqual(folders, ["Saves/Person/Pose/don", "Custom/Atom/Person/Pose/mine"])
        self.assertEqual(len(errors), 3)
        self.assertEqual(settings_file.validate_pose_folders("x")[0], [])


if __name__ == "__main__":
    unittest.main()
