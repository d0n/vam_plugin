"""Version 76: one Add Pose button with VaM's native file browser shortcuts (user folders + .var packages), the v75
recursive pose scan and poses.folders removed, generic program start through a start_program-<name> file trigger
(no whitelist), restart_request after 60 s and the watchdog task unchanged."""
from __future__ import annotations

import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from aibody_companion import __version__, orchestrator, program_trigger, settings_file
from aibody_companion.program_trigger import ProgramTriggers, find_program, program_name, start_program

ROOT = Path(__file__).resolve().parents[2]


def src(name: str) -> str:
    return (ROOT / "src" / "AIBody" / name).read_text(encoding="utf-8")


class Clock:
    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class Version76(unittest.TestCase):
    def test_version_76_everywhere(self):
        self.assertEqual(__version__, "76")
        self.assertIn('PluginVersion = "76"', src("AIBody.cs"))
        self.assertIn('version = "76"', (ROOT / "companion" / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((ROOT / "packaging" / "AIBody.json").read_text(encoding="utf-8"))["version"], 76)
        self.assertIn("d0n.AIBody.76:", (ROOT / "examples" / "scenes" / "AI-Buddy.json").read_text(encoding="utf-8"))
        self.assertIn("Status: version 76, package", (ROOT / "README.md").read_text(encoding="utf-8"))
        notes = (ROOT / "docs" / "RELEASE_NOTES_NEXT.md").read_text(encoding="utf-8")
        for s in ("Release notes of version 76", "GetShortCutsForDirectory", "start_program-", "App Paths",
                  "always deleted", "No whitelist", "## Not solved / unclear"):
            self.assertIn(s, notes)
        self.assertIn("## T134", (ROOT / "docs" / "TEST_PROTOCOL.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "RELEASE_NOTES_V75.md").exists())

    def test_notes_english_only_and_bold_open_items(self):
        notes = (ROOT / "docs" / "RELEASE_NOTES_NEXT.md").read_text(encoding="utf-8")
        open_part = notes.split("## Not solved / unclear", 1)[1].split("Test step:", 1)[0]
        bullets = [l for l in open_part.splitlines() if l.startswith("- ")]
        self.assertGreaterEqual(len(bullets), 5)
        for b in bullets:
            self.assertTrue(b.startswith("- **") and b.rstrip().endswith("**"), b)
        for word in ("Leon", " und ", " nicht ", "Schalter"):
            self.assertNotIn(word, notes)


class AddPoseTests(unittest.TestCase):
    def test_one_add_pose_button_with_native_browser_shortcuts(self):
        body = src("Body.cs")
        buttons = re.findall(r'page\.Button\("(Add Pose[^"]*)"', body)
        self.assertEqual(buttons, ["Add Pose"])
        self.assertNotIn("Add Pose (Custom)", body)
        self.assertNotIn("Add Pose (Saves)", body)
        self.assertNotIn("StartAddPoseCustom", body)
        self.assertIn("FileManagerSecure.GetShortCutsForDirectory(f)", body)
        self.assertIn('GetMediaPathDialog(OnPoseFileChosen, "vap", folder, false, true, false, null, false, shortCuts)', body)
        self.assertIn("PoseBrowseShortcutFolders = { PoseBrowseFolder, PoseBrowseFolderSaves }", body)
        self.assertIn('PoseBrowseFolder = "Custom/Atom/Person/Pose"', body)
        self.assertIn('PoseBrowseFolderSaves = "Saves/Person/Pose"', body)
        self.assertIn("_addPosePose = path;", body)   # full path, also Package:/ paths
        self.assertNotIn('poses["folders"]', body)
        self.assertNotIn("ExtraFolders", body)

    def test_no_duplicate_button_labels_in_any_method(self):
        for f in sorted((ROOT / "src" / "AIBody").glob("*.cs")):
            code = f.read_text(encoding="utf-8")
            for m in re.finditer(r"\n        (?:public|private|internal)[^\n]*\([^\n]*\)\s*\n        \{(.*?)\n        \}", code, re.S):
                labels = re.findall(r'page\.Button(?:Ref)?\("([^"]+)"', m.group(1))
                self.assertEqual(len(labels), len(set(labels)), f"{f.name}: duplicate button labels {labels}")

    def test_recursive_scan_removed(self):
        pc = src("PoseController.cs")
        self.assertIn('PoseFolders = { "Custom/Atom/Person/Pose", "Custom/Atom/Person/Pose/AIBody" }', pc)
        self.assertIn("MaxPoseFiles = 200", pc)
        for gone in ("MaxScanDepth", "MaxScanFolders", "GetDirectories", "ExtraFolders", "SetExtraFolders", "ScanFolder("):
            self.assertNotIn(gone, pc)
        self.assertIn("the saved pose path was not found or is unreadable", pc)   # v75 warning stays
        self.assertIn("PoseKeyFor(path, _poseFiles)", pc)

    def test_stubs_declare_the_browser_api(self):
        stubs = (ROOT / "tools" / "stubs" / "VaMStubs.cs").read_text(encoding="utf-8")
        self.assertIn("public static List<ShortCut> GetShortCutsForDirectory(string dir", stubs)
        self.assertIn("List<MVR.FileManagementSecure.ShortCut> shortCuts = null", stubs)
        self.assertIn("Version 76: Add Pose uses the long form", (ROOT / "docs" / "API_AUDIT.md").read_text(encoding="utf-8"))

    def test_pose_folders_config_ignored_without_warning(self):
        data = {"version": settings_file.VERSION,
                "poses": {"commands": [{"command": "sit down", "pose": "Author.Pack.3:/Custom/Atom/Person/Pose/sit.vap"}],
                          "folders": ["Saves/Person/Pose/don"]}}
        result, errors = settings_file.validate(data)
        self.assertNotIn("folders", result.get("poses", {}))
        self.assertFalse([e for e in errors if "folders" in e], errors)
        self.assertFalse(hasattr(settings_file, "validate_pose_folders"))


class PluginTriggerTests(unittest.TestCase):
    def test_plugin_writes_empty_trigger_file(self):
        code = src("AppLink.cs")
        self.assertIn('TriggerDir = DataRoot + "/triggers"', code)
        self.assertIn('StartProgramPrefix = "start_program-"', code)
        self.assertIn('StartProgramExtension = ".trigger"', code)
        self.assertIn('FileManagerSecure.WriteAllText(TriggerDir + "/" + name, "")', code)
        self.assertIn('new JSONStorableAction("Start program", StartProgramFromField)', code)
        self.assertIn('ProgramToStartLabel = "Program to start"', code)
        self.assertIn("_plugin.RegisterString(_programJson)", code)
        self.assertIn('page.Button("Start program", StartProgramFromField)', code)
        for banned in ("System.IO", "System.Diagnostics", "Process.Start", "enum "):
            self.assertNotIn(banned, code)

    def test_restart_request_and_watchdog_unchanged(self):
        code = src("AppLink.cs")
        self.assertIn("RestartRequestAfter = 60f", code)
        self.assertIn('"Request Companion restart"', code)
        iss = (ROOT / "packaging" / "companion" / "AIBodyCompanion.iss").read_bytes()
        self.assertNotIn(b"\n", iss.replace(b"\r\n", b""))
        text = iss.decode("utf-8")
        line = [l for l in text.splitlines() if l.startswith('Name: "watchdogautostart"')][0]
        self.assertIn("Flags: unchecked", line)
        for l in text.splitlines():
            if l.startswith('Name: "grokbot'):
                self.assertIn("unchecked", l)


class ProgramNameTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(program_name("start_program-notepad"), "notepad")
        self.assertEqual(program_name("start_program-notepad.trigger"), "notepad")
        self.assertEqual(program_name("start_program-notepad.exe.trigger"), "notepad.exe")
        self.assertEqual(program_name("start_program-Grok Bot.txt"), "Grok Bot")
        self.assertEqual(program_name("START_PROGRAM-calc.x"), "calc")
        self.assertEqual(program_name("start_program-.trigger"), ".trigger")
        self.assertEqual(program_name("start_program-"), "")
        self.assertEqual(program_name("start_program-...trigger"), "")
        self.assertIsNone(program_name("restart.json"))
        self.assertIsNone(program_name("selftest.txt"))


class FindProgramTests(unittest.TestCase):
    def test_order_path_app_paths_folders(self):
        calls: list[str] = []

        def which(n):
            calls.append("which")
            return "C:/Windows/notepad.exe" if n == "notepad" else None

        def app(n):
            calls.append("app")
            return "C:/Apps/foo.exe" if n == "foo" else ""

        self.assertEqual(find_program("notepad", vam_root=None, folders=[], which=which, app_paths=app),
                         ("C:/Windows/notepad.exe", "PATH"))
        self.assertEqual(find_program("foo", vam_root=None, folders=[], which=which, app_paths=app),
                         ("C:/Apps/foo.exe", "App Paths"))
        with tempfile.TemporaryDirectory() as d:
            comp, vam = Path(d) / "comp", Path(d) / "vam"
            comp.mkdir()
            vam.mkdir()
            (vam / "tool.bat").write_text("x")
            (comp / "helper.exe").write_text("x")
            got = find_program("tool", vam_root=vam, folders=[comp, vam], which=lambda n: None, app_paths=lambda n: "",
                               pathext=".EXE;.BAT")
            self.assertEqual(got, (os.path.join(str(vam), "tool.bat"), f"folder {vam}"))
            got = find_program("helper", vam_root=vam, folders=[comp, vam], which=lambda n: None,
                               app_paths=lambda n: "", pathext=".EXE")
            self.assertEqual(got[0], os.path.join(str(comp), "helper.exe"))
            self.assertEqual(find_program("nothing", vam_root=vam, folders=[comp, vam], which=lambda n: None,
                                          app_paths=lambda n: "", pathext=".EXE"), ("", ""))

    def test_default_folders_are_companion_and_vam(self):
        seen: list[str] = []
        find_program("zz", vam_root="/vam", which=lambda n: None, app_paths=lambda n: "",
                     is_file=lambda p: seen.append(p) or False, pathext="")
        self.assertIn(os.path.join(str(program_trigger.companion_dir()), "zz"), seen)
        self.assertIn(os.path.join(str(Path("/vam")), "zz"), seen)

    def test_app_paths_off_windows_is_empty(self):
        if os.name != "nt":
            self.assertEqual(program_trigger.app_paths_lookup("notepad"), "")

    def test_start_program_detached_or_shell(self):
        got: list = []
        start_program("C:/x/app.exe", popen=lambda *a, **k: got.append(("popen", a[0])), startfile=lambda p: got.append(("shell", p)))
        start_program("C:/x/link.lnk", popen=lambda *a, **k: got.append(("popen", a[0])), startfile=lambda p: got.append(("shell", p)))
        self.assertEqual(got, [("popen", ["C:/x/app.exe"]), ("shell", "C:/x/link.lnk")])


class TriggerFolderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.folder = program_trigger.trigger_folder(self.root)
        self.folder.mkdir(parents=True)
        self.started: list[str] = []

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, finder, starter=None, clock=None):
        return ProgramTriggers(self.root, clock=clock or Clock(), finder=finder,
                               starter=starter or (lambda p: self.started.append(p)))

    def test_folder_location(self):
        self.assertEqual(self.folder, self.root / "Saves" / "PluginData" / "AIBody" / "triggers")

    def test_found_started_and_deleted(self):
        (self.folder / "start_program-notepad.trigger").write_text("")
        t = self.make(lambda n: ("C:/Windows/notepad.exe", "PATH"))
        with self.assertLogs("aibody_companion.program_trigger", "INFO"):
            self.assertEqual(t.poll(), [("notepad", "started")])
        self.assertEqual(self.started, ["C:/Windows/notepad.exe"])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_not_found_still_deleted_with_warning(self):
        (self.folder / "start_program-doesnotexist.trigger").write_text("")
        t = self.make(lambda n: ("", ""))
        with self.assertLogs("aibody_companion.program_trigger", "WARNING") as cm:
            self.assertEqual(t.poll(), [("doesnotexist", "not found")])
        self.assertIn("not found", cm.output[0])
        self.assertEqual(self.started, [])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_start_failure_and_lookup_error_still_deleted(self):
        (self.folder / "start_program-a.trigger").write_text("")
        (self.folder / "start_program-b.trigger").write_text("")

        def boom(p):
            raise OSError("access denied")

        def finder(n):
            if n == "b":
                raise RuntimeError("registry broken")
            return ("C:/a.exe", "PATH")

        t = self.make(finder, starter=boom)
        with self.assertLogs("aibody_companion.program_trigger", "WARNING"):
            self.assertEqual(t.poll(), [("a", "failed"), ("b", "not found")])
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_no_name_deleted_other_files_kept(self):
        (self.folder / "start_program-").write_text("")
        (self.folder / "readme.txt").write_text("keep")
        t = self.make(lambda n: ("C:/x.exe", "PATH"))
        with self.assertLogs("aibody_companion.program_trigger", "WARNING"):
            self.assertEqual(t.poll(), [("", "no name")])
        self.assertEqual([p.name for p in self.folder.iterdir()], ["readme.txt"])

    def test_no_whitelist_any_found_program_starts(self):
        for n in ("cmd", "regedit", "some tool"):
            (self.folder / f"start_program-{n}.trigger").write_text("")
        t = self.make(lambda n: (f"C:/{n}.exe", "PATH"))
        with self.assertLogs("aibody_companion.program_trigger", "INFO"):
            t.poll()
        self.assertEqual(sorted(self.started), ["C:/cmd.exe", "C:/regedit.exe", "C:/some tool.exe"])

    def test_undeletable_file_runs_once(self):
        (self.folder / "start_program-x.trigger").write_text("")
        t = self.make(lambda n: ("C:/x.exe", "PATH"))
        t._delete = lambda p: False  # type: ignore[method-assign]
        with self.assertLogs("aibody_companion.program_trigger", "INFO"):
            t.poll()
        t.poll()
        self.assertEqual(self.started, ["C:/x.exe"])

    def test_missing_folder_and_tick_interval(self):
        clock = Clock()
        t = ProgramTriggers(self.root / "nowhere", clock=clock, finder=lambda n: ("", ""), starter=lambda p: None)
        self.assertEqual(t.poll(), [])
        t2 = self.make(lambda n: ("C:/x.exe", "PATH"), clock=clock)
        with self.assertLogs("aibody_companion.program_trigger", "INFO"):
            (self.folder / "start_program-x.trigger").write_text("")
            t2.tick()
        (self.folder / "start_program-y.trigger").write_text("")
        clock.t += 0.5
        self.assertEqual(t2.tick(), [])   # not yet
        clock.t += 0.6
        with self.assertLogs("aibody_companion.program_trigger", "INFO"):
            self.assertEqual(t2.tick(), [("y", "started")])


class OrchestratorHookTests(unittest.TestCase):
    def test_tick_polls_triggers(self):
        code = (ROOT / "companion" / "aibody_companion" / "orchestrator.py").read_text(encoding="utf-8")
        self.assertIn("self._program_triggers_tick()", code)
        self.assertIn("ProgramTriggers(config.vam_root, clock=self._clock)", code)
        self.assertTrue(hasattr(orchestrator.Companion, "_program_triggers_tick"))


if __name__ == "__main__":
    unittest.main()
