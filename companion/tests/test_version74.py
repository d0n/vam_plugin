"""Version 74 (SOP-39): Grok Bot mode hides the Voice tab and Mute AI (no double replies), the idle pose pool menu is
gone, the idle interval goes down to 1 s, a pose apply holds Freeze Motion and Sound (restored exactly), POST /api/mute
for Carina, and the Grok Bot exe lookup (config path, PATH, uninstall entry, LOCALAPPDATA Programs) with a clear error."""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from aibody_companion import __version__, bridge, grok_bot_setup, settings_file
from aibody_companion.remote import RemoteControl
from aibody_companion.remote import core
from aibody_companion.remote.core import RemoteError, parse_action
from tests.fakes import FakeClock

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "AIBody"
ISS = ROOT / "packaging" / "companion" / "AIBodyCompanion.iss"
BS = chr(92)


def src(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def code(text: str) -> str:
    return re.sub(r"//.*|/\*.*?\*/", "", text, flags=re.S)


def no_line_comments(text: str) -> str:
    return re.sub(r"//[^\n]*", "", text)


class GrokBotModeUi(unittest.TestCase):
    """Items 1, 2, 6a."""

    def test_driver_read_from_config_on_load_and_reload(self):
        link, main = src("AppLink.cs"), src("AIBody.cs")
        self.assertIn("public void AdoptDriver(JSONClass root)", link)
        self.assertIn('public const string GrokBotDriver = "grok_bot";', link)
        self.assertIn("public bool GrokBotActive { get { return _grokBot; } }", link)
        self.assertEqual(main.count("_link.AdoptDriver(file)"), 2)   # first read and Reload config.json
        self.assertEqual(main.count("OnDriverChanged();"), 2)

    def test_voice_tab_hidden_and_left_cleanly(self):
        main = src("AIBody.cs")
        self.assertIn("_tabButtons[VoiceTab].gameObject.SetActive(!GrokBotActive);", main)
        self.assertIn("if (index == VoiceTab && GrokBotActive) index = FirstTabWithoutVoice;", main)
        self.assertIn("if (_tab == VoiceTab && GrokBotActive) ShowTab(FirstTabWithoutVoice);", main)
        self.assertIn('Tabs = { "Voice", "AI Character"', re.sub(r"\s+", " ", main).replace('{ "Voice"', '{ "Voice"'))
        self.assertIn("private const int VoiceTab = 0;", main)

    def test_connection_section_only_on_the_voice_tab(self):
        main = no_line_comments(src("AIBody.cs"))
        self.assertEqual(main.count("_link.BuildConnectionSection("), 1)
        show = main[main.index("private void ShowTab(int index)"):]
        self.assertLess(show.index("index = FirstTabWithoutVoice"), show.index("_link.BuildConnectionSection("))

    def test_mute_toggle_and_token_hint_only_for_the_api_variant(self):
        link = src("AppLink.cs")
        self.assertIn("if (!_grokBot) page.Toggle(_mutedJson);", link)
        self.assertEqual(no_line_comments(link).count("page.Toggle(_mutedJson)"), 1)
        self.assertIn("if (_grokBot) return false;   // version 74", link)

    def test_late_say_after_fallback_is_not_spoken_twice(self):
        clock = FakeClock()
        q = bridge.BridgeQueue(clock=clock)
        q.configure({"claim_timeout_s": 4, "no_consumer_timeout_s": 600})
        q.since(0)
        e = q.push("user_said", text="hello")
        clock.advance(4.5)
        self.assertEqual([x["state"] for x in q.due()], ["fallback"])
        remote = RemoteControl({"enabled": True, "http_port": 0, "osc_port": 0, "token": "t" * 32})
        remote.bridge = q
        with self.assertRaises(RemoteError) as ctx:
            remote.submit("say", {"text": "late answer"}, "http")
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn(str(e["id"]), str(ctx.exception))
        remote.submit("say", {"text": "a new line of her own"}, "http")   # only the first late say is dropped

    def test_say_spoken_when_no_fallback_or_too_late(self):
        clock = FakeClock()
        q = bridge.BridgeQueue(clock=clock)
        q.configure({"claim_timeout_s": 4, "no_consumer_timeout_s": 600})
        q.since(0)
        remote = RemoteControl({"enabled": True, "http_port": 0, "osc_port": 0, "token": "t" * 32})
        remote.bridge = q
        remote.submit("say", {"text": "nothing happened yet"}, "http")
        q.push("user_said", text="hi")
        remote.submit("say", {"text": "answers the open event"}, "http")
        q.push("user_said", text="again")
        clock.advance(4.5)
        q.due()
        clock.advance(core.LATE_SAY_WINDOW_S + 1)
        remote.submit("say", {"text": "much later"}, "http")


class IdlePoolRemoved(unittest.TestCase):
    """Item 3."""

    def test_no_menu_in_the_plugin(self):
        body = no_line_comments(src("Body.cs"))
        self.assertNotIn("page.Popup(_idlePoolJson)", body)
        self.assertNotIn("SettingsDefaults.Chooser(_plugin, _idlePoolJson)", body)
        self.assertNotIn("RegisterStringChooser(_idlePoolJson)", body)
        self.assertIn("private bool IdleAllFiles { get { return false; } }", body)
        self.assertNotIn('body["idle_pose_pool"]', body)
        self.assertNotIn('Protocol.Has(body, "idle_pose_pool")', body)
        self.assertNotIn('Protocol.Has(body, "idle_poses_all_files")', body)

    def test_companion_ignores_legacy_keys(self):
        self.assertNotIn("idle_pose_pool", settings_file.DEFAULTS["body"])
        for given in ({"idle_pose_pool": "all"}, {"idle_poses_all_files": True}, {"idle_pose_pool": "x", "idle_poses_all_files": False}):
            data, _ = settings_file.validate({"body": dict(given)})
            self.assertNotIn("idle_pose_pool", data["body"])
            self.assertNotIn("idle_poses_all_files", data["body"])
        schema = json.loads((ROOT / "protocol" / "schema" / "config.schema.json").read_text(encoding="utf-8"))
        self.assertNotIn("idle_pose_pool", schema["properties"]["body"]["properties"])
        example = json.loads((ROOT / "examples" / "config.json").read_text(encoding="utf-8"))
        self.assertNotIn("idle_pose_pool", example["body"])


class IdleIntervalFloor(unittest.TestCase):
    """Item 4."""

    def test_one_second_everywhere(self):
        sched = src("IdlePoses.cs")
        self.assertIn("public const float LowestSeconds = 1f;", sched)
        self.assertIn("public const float HighestSeconds = 18000f;", sched)
        self.assertIn("public const float DefaultIntervalSeconds = 30f;", sched)
        self.assertEqual(settings_file.RANGES[("body", "idle_pose_interval_s")], (1.0, 18000.0))
        self.assertEqual(settings_file.DEFAULTS["body"]["idle_pose_interval_s"], 30.0)
        schema = json.loads((ROOT / "protocol" / "schema" / "config.schema.json").read_text(encoding="utf-8"))
        node = schema["properties"]["body"]["properties"]["idle_pose_interval_s"]
        bounds = [a for a in node["anyOf"] if a.get("type") == "number"][0]
        self.assertEqual((bounds["minimum"], bounds["maximum"]), (1.0, 18000.0))
        for given, want in ((1, 1.0), (0.5, 1.0), (0, 1.0), (2.5, 2.5), (99999, 18000.0)):
            data, _ = settings_file.validate({"body": {"idle_pose_interval_s": given}})
            self.assertEqual(data["body"]["idle_pose_interval_s"], want, given)
        self.assertIn("range 1 to 18000 s", src("Body.cs"))


class PoseApplyFreeze(unittest.TestCase):
    """Item 5: only VaM's official switches (E39 PauseSimulation, E46 freezeAnimation / SetFreezeAnimation)."""

    def setUp(self):
        self.pose = src("PoseController.cs")
        self.block = self.pose[self.pose.index("public static class PoseApplyFreeze"):self.pose.index("public class PlacementSnapshot")]

    def test_saves_sets_and_restores_exactly(self):
        b = self.block
        self.assertIn("_motionWas = sc.freezeAnimation;", b)
        self.assertIn("if (!_motionWas) sc.SetFreezeAnimation(true);", b)
        self.assertIn('sc.PauseSimulation(PauseFrames, "AIBody: pose apply");', b)
        self.assertIn("if (sc != null && sc.freezeAnimation != _motionWas) sc.SetFreezeAnimation(_motionWas);", b)
        self.assertIn("if (_active) { _left = HoldSeconds; return; }", b)   # nested: the first saved state wins

    def test_wired_around_the_load_with_restore_on_error_and_teardown(self):
        load = self.pose[self.pose.index("PoseApplyFreeze.Begin(Short(path));"):]
        self.assertLess(load.index("PoseApplyFreeze.Begin"), load.index('presets.CallAction("LoadPreset")'))
        catch = load[load.index("catch (Exception)"):load.index("throw;")]
        self.assertIn("PoseApplyFreeze.Restore();", catch)
        self.assertIn("PoseApplyFreeze.Tick(dt);", self.pose)
        self.assertIn("PoseApplyFreeze.Restore();", src("AIBody.cs"))

    def test_only_audited_api(self):
        stubs = (ROOT / "tools" / "stubs" / "VaMStubs.cs").read_text(encoding="utf-8")
        self.assertIn("public void SetFreezeAnimation(bool freeze) { } // E46", stubs)
        self.assertIn("public bool freezeAnimation;", stubs)
        self.assertIn("| E46 |", (ROOT / "docs" / "API_AUDIT.md").read_text(encoding="utf-8"))
        for bad in ("AudioListener", "timeScale", "Time.timeScale"):
            self.assertNotIn(bad, no_line_comments(self.block))


class CarinaMute(unittest.TestCase):
    """Item 6b."""

    def test_commands(self):
        self.assertIn("mute", core.ACTIONS)
        self.assertEqual(parse_action("mute", {"command": "Carina tranquilo"})["muted"], True)
        for text in ("Carina según", "carina segun", "CARINA SEGÚN", " Carina según! "):
            self.assertEqual(parse_action("mute", {"command": text})["muted"], False, text)
        self.assertEqual(parse_action("mute", {"muted": True}), {"muted": True, "by": "api"})
        self.assertEqual(parse_action("mute", {"muted": "false"})["muted"], False)
        for bad in ({"command": "Sophie tranquilo"}, {}, {"muted": "maybe"}):
            with self.assertRaises(RemoteError):
                parse_action("mute", bad)

    def test_runs_set_muted_with_token_like_every_action(self):
        text = (ROOT / "companion" / "aibody_companion" / "remote" / "core.py").read_text(encoding="utf-8")
        self.assertIn('app.set_muted(bool(p["muted"]), f"remote: {p.get(\'by\') or \'api\'}")', text)
        self.assertNotIn("mute", core.REPLY_ACTIONS)
        self.assertIn("POST /api/mute", (ROOT / "docs" / "REMOTE.md").read_text(encoding="utf-8"))

    def test_queued_through_submit(self):
        remote = RemoteControl({"enabled": True, "http_port": 0, "osc_port": 0, "token": "t" * 32})
        remote.submit("mute", {"command": "Carina tranquilo"}, "http")
        remote.submit("mute", {"command": "Carina según"}, "http")


class GrokBotExe(unittest.TestCase):
    """Item 7."""

    def test_order_config_then_path_then_registry_then_localappdata(self):
        files = {"C:/cfg/Grok Bot.exe", "C:/L/Programs/Grok Bot/Grok Bot.exe"}
        isf = lambda p: p.replace(BS, "/") in files
        which = lambda n: "C:/path/Grok Bot.exe" if n == "Grok Bot" else None
        env = {"LOCALAPPDATA": "C:/L"}
        f = grok_bot_setup.find_grok_bot_exe
        self.assertEqual(f("C:/cfg/Grok Bot.exe", which=which, env=env, registry=lambda: "R", is_file=isf)[0], "C:/cfg/Grok Bot.exe")
        self.assertEqual(f("C:/cfg", which=which, env=env, registry=lambda: "R", is_file=isf)[0].replace(BS, "/"), "C:/cfg/Grok Bot.exe")
        exe, notes = f("C:/missing.exe", which=which, env=env, registry=lambda: "R", is_file=isf)
        self.assertEqual(exe, "C:/path/Grok Bot.exe")
        self.assertIn("does not exist; trying PATH", notes[0])
        self.assertEqual(f("", which=lambda n: None, env=env, registry=lambda: "R.exe", is_file=isf)[0], "R.exe")
        self.assertEqual(f("", which=lambda n: None, env=env, registry=lambda: "", is_file=isf)[0].replace(BS, "/"),
                         "C:/L/Programs/Grok Bot/Grok Bot.exe")
        exe, notes = f("", which=lambda n: None, env={}, registry=lambda: "", is_file=isf)
        self.assertEqual(exe, "")
        self.assertIn(grok_bot_setup.NOT_FOUND_MESSAGE, notes[-1])

    def test_message_is_clear(self):
        m = grok_bot_setup.NOT_FOUND_MESSAGE
        for s in ("not found", "installation may have failed", "not in PATH", "ai.grok_bot_exe_path", "config.json"):
            self.assertIn(s, m)

    def test_start_uses_config_and_reports_not_found(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(settings_file.settings_path(d))
            cfg.parent.mkdir(parents=True, exist_ok=True)
            cfg.write_text(json.dumps({"ai": {"grok_bot_exe_path": "/opt/gb/Grok Bot.exe"}}), encoding="utf-8")
            started, shown = [], []
            code_ = grok_bot_setup.start_grok_bot(d, popen=lambda a, **k: started.append(a), show_error=shown.append,
                                                  which=lambda n: None, env={}, registry=lambda: "",
                                                  is_file=lambda p: p == "/opt/gb/Grok Bot.exe")
            self.assertEqual((code_, started, shown), (0, [["/opt/gb/Grok Bot.exe"]], []))
            code_ = grok_bot_setup.start_grok_bot(d, popen=lambda a, **k: started.append(a), show_error=shown.append,
                                                  which=lambda n: None, env={}, registry=lambda: "", is_file=lambda p: False)
            self.assertEqual(code_, 1)
            self.assertIn("installation may have failed", shown[0])
            log = (Path(d) / "Saves" / "PluginData" / "AIBody" / "logs" / "grok_bot_setup.log").read_text(encoding="utf-8")
            self.assertIn("started /opt/gb/Grok Bot.exe", log)
            self.assertIn("not in PATH", log)

    def test_config_key_and_schema(self):
        self.assertEqual(settings_file.DEFAULTS["ai"]["grok_bot_exe_path"], "")
        data, problems = settings_file.validate({"ai": {"grok_bot_exe_path": "D:/Grok Bot/Grok Bot.exe"}})
        self.assertEqual(data["ai"]["grok_bot_exe_path"], "D:/Grok Bot/Grok Bot.exe")
        schema = json.loads((ROOT / "protocol" / "schema" / "config.schema.json").read_text(encoding="utf-8"))
        self.assertIn("grok_bot_exe_path", schema["properties"]["ai"]["properties"])

    def test_setup_runs_the_helper_before_the_companion(self):
        iss = ISS.read_text(encoding="utf-8")
        lines = iss.splitlines()
        start = lines.index("[Run]") + 1
        end = next(i for i in range(start, len(lines)) if lines[i].startswith("["))
        run = [l for l in lines[start:end] if l.strip() and not l.startswith(";")]
        grok = next(l for l in run if "Start Grok Bot now" in l)
        companion = next(l for l in run if 'Description: "Launch AIBody Companion now"' in l)
        self.assertEqual(run.index(grok) + 1, run.index(companion))
        self.assertIn('Parameters: "--start-grok-bot --vam-root ""{code:VamDirArg}""";', grok)
        self.assertIn("Tasks: grokbot" + BS + "local;", grok)
        self.assertIn("skipifsilent", grok)
        self.assertNotIn("nowait", grok)   # the helper returns at once; waiting keeps the order
        self.assertEqual(companion.strip(), 'Filename: "{app}' + BS + 'AIBody Companion.exe"; Description: '
                         '"Launch AIBody Companion now"; Flags: nowait postinstall skipifsilent')
        self.assertNotIn("FindGrokBotExe()", iss)
        win = (ROOT / "companion" / "aibody_companion" / "winapp.py").read_text(encoding="utf-8")
        self.assertIn('"--start-grok-bot"', win)
        self.assertIn("grok_bot_setup.start_grok_bot(args.vam_root)", win)


class Version74(unittest.TestCase):
    @unittest.skip("superseded in version 75: version bump, see test_version75")
    def test_version_74_everywhere(self):
        self.assertEqual(__version__, "74")
        self.assertIn('PluginVersion = "74"', src("AIBody.cs"))
        self.assertIn('version = "74"', (ROOT / "companion" / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((ROOT / "packaging" / "AIBody.json").read_text(encoding="utf-8"))["version"], 74)
        self.assertIn("d0n.AIBody.74:", (ROOT / "examples" / "scenes" / "AI-Buddy.json").read_text(encoding="utf-8"))
        self.assertIn("Status: version 74, package", (ROOT / "README.md").read_text(encoding="utf-8"))
        notes = (ROOT / "docs" / "RELEASE_NOTES_NEXT.md").read_text(encoding="utf-8")
        for s in ("Release notes of version 74", "/api/mute", "Carina tranquilo", "grok_bot_exe_path", "1 s"):
            self.assertIn(s, notes)
        self.assertIn("## T132", (ROOT / "docs" / "TEST_PROTOCOL.md").read_text(encoding="utf-8"))
        self.assertIn("(version 74, release;", (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "RELEASE_NOTES_V73.md").exists())

    def test_grok_bot_tasks_stay_unchecked_and_crlf(self):
        iss = ISS.read_text(encoding="utf-8")
        for name in ('"grokbot"', '"grokbot' + BS + 'local"', '"grokbot' + BS + 'cloud"'):
            line = next(l for l in iss.splitlines() if l.startswith(f"Name: {name};"))
            self.assertRegex(line, r"Flags: [^;]*\bunchecked\b", name)
        raw = ISS.read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_no_enum_and_no_idleposer_in_the_plugin(self):
        for f in SRC.glob("*.cs"):
            text = code(f.read_text(encoding="utf-8"))
            self.assertIsNone(re.search(r"\benum\s+[A-Za-z_]", text), f.name)
            self.assertNotIn("IdlePoser", text, f.name)

    def test_no_real_name(self):
        bad = "L" + "eon"
        for p in [ROOT / "docs" / "RELEASE_NOTES_NEXT.md", ROOT / "docs" / "SPEC.md", Path(__file__)]:
            self.assertNotIn(bad, p.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
