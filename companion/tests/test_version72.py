"""Version 72: the installer removes old d0n.AIBody.<n>.var AND the matching AddonPackagesUserPrefs/d0n.AIBody.<n>.prefs
(the legacy names stay) after the new package is in place. The Inno Setup
script cannot run here, so these tests pin its structure; the Windows CI job (companion-windows.yml) runs the real setup."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from aibody_companion import __version__

ROOT = Path(__file__).resolve().parents[2]
ISS = ROOT / "packaging" / "companion" / "AIBodyCompanion.iss"
WF = ROOT / ".github" / "workflows" / "companion-windows.yml"


def block(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


class Python(unittest.TestCase):
    """A Python twin of IsNumberedName / IsLegacyName / the keep rule, to pin the intended name matching."""

    @staticmethod
    def numbered(name: str, prefix: str, ext: str) -> bool:
        if len(name) <= len(prefix) + len(ext):
            return False
        if name[:len(prefix)].lower() != prefix.lower() or name[len(name) - len(ext):].lower() != ext.lower():
            return False
        mid = name[len(prefix):len(name) - len(ext)]
        return mid != "" and all("0" <= c <= "9" for c in mid)

    def test_name_rules(self):
        n = self.numbered
        self.assertTrue(n("d0n.AIBody.41.prefs", "d0n.AIBody.", ".prefs"))
        self.assertTrue(n("d0n.AIBody.7.var", "d0n.AIBody.", ".var"))
        for bad in ("d0n.AIBody.x.prefs", "d0n.AIBody..prefs", "d0n.AIBody.41.prefs.bak", "other.AIBody.1.prefs",
                    "d0n.AIBodySession.3.prefs", "d0n.AIBody.4 1.prefs"):
            self.assertFalse(n(bad, "d0n.AIBody.", ".prefs"), bad)
        self.assertTrue(n("d0n.AIBodyPerson2.2.prefs", "d0n.AIBodyPerson2.", ".prefs"))
        self.assertFalse(n("d0n.AIBodyPerson2.2.prefs", "d0n.AIBodyPerson.", ".prefs"))


class InstallerCleanup(unittest.TestCase):
    def setUp(self):
        self.iss = ISS.read_text(encoding="utf-8")

    def test_version_72_everywhere(self):
        self.assertEqual(__version__, "72")
        self.assertIn('PluginVersion = "72"', (ROOT / "src" / "AIBody" / "AIBody.cs").read_text(encoding="utf-8"))
        self.assertIn('version = "72"', (ROOT / "companion" / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((ROOT / "packaging" / "AIBody.json").read_text(encoding="utf-8"))["version"], 72)
        self.assertIn("d0n.AIBody.72:", (ROOT / "examples" / "scenes" / "AI-Buddy.json").read_text(encoding="utf-8"))
        self.assertIn("Status: version 72, package `d0n.AIBody.72.var`, release `v72`",
                      (ROOT / "README.md").read_text(encoding="utf-8"))
        notes = (ROOT / "docs" / "RELEASE_NOTES_NEXT.md").read_text(encoding="utf-8")
        for s in ("Release notes of version 72", "AddonPackagesUserPrefs", "d0n.AIBody.72.prefs", "T130"):
            self.assertIn(s, notes)
        self.assertIn("## T130", (ROOT / "docs" / "TEST_PROTOCOL.md").read_text(encoding="utf-8"))
        self.assertIn("(version 72, release;", (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "RELEASE_NOTES_V71.md").exists())

    def test_crlf_kept(self):
        raw = ISS.read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))

    def test_helpers_match_exact_names_only(self):
        body = block(self.iss, "function IsNumberedName", "{ Version 72: file names directly in Folder")
        self.assertIn("(Middle[I] < '0') or (Middle[I] > '9')", body)
        self.assertNotIn("Legacy", self.iss)   # the legacy names are not handled
        lst = block(self.iss, "function ListOwn", "{ The own packages directly in")
        self.assertIn("if not DirExists(Folder) then exit;", lst)
        self.assertIn("FILE_ATTRIBUTE_DIRECTORY", lst)   # no sub folders
        self.assertIn("FindFirst(Folder + '\\d0n.AIBody*' + Ext, Rec)", lst)

    def test_prefs_cleanup_logic(self):
        prefs = block(self.iss, "procedure DeleteOldPrefs", "{ The companion version this setup's AppId")
        self.assertIn("'AddonPackagesUserPrefs'", prefs)
        self.assertIn("if not DirExists(Folder) then", prefs)       # a missing folder is only logged
        self.assertIn("does not exist yet", prefs)
        self.assertNotIn("ForceDirectories", prefs)                 # ... and never created
        self.assertIn("ListOwn(Folder, '.prefs')", prefs)
        self.assertIn("DeleteListed(Folder, '.prefs', KeepPrefs)", prefs)
        deleted = block(self.iss, "function DeleteListed", "{ Version 72: VaM's per-package")
        self.assertIn("CompareText(Names[I], Keep) <> 0", deleted)  # this version's file stays
        self.assertIn("Log('Deleted '", deleted)
        self.assertIn("Log('Could not delete '", deleted)           # a locked file never fails the setup
        self.assertIn("ThisPrefs = 'd0n.AIBody.{#AppVersion}.prefs';", self.iss)

    def test_cleanup_only_after_the_new_package_is_verified(self):
        place = block(self.iss, "procedure PlacePackage", "\nprocedure CurStepChanged")
        guard = place.index("if not PackageInPlace(NewVar) then")
        failed = place[guard:place.index("Log('Package: ' + NewVar + ' in place")]
        self.assertIn("exit;", failed)
        for call in ("DeleteOwnVars(Dir, ThisVar);", "DeleteOldPrefs(Dir, ThisPrefs);"):
            self.assertGreater(place.index(call), guard, call)
            self.assertNotIn(call, failed)
        before = place[:place.index("DeleteOldPrefs(Dir, ThisPrefs);")]   # the prefs step never fails the setup
        self.assertTrue(before.rstrip().endswith("try"))
        self.assertIn("except", place)
        step = block(self.iss, "procedure CurStepChanged", "\nend;")
        self.assertIn("if CurStep <> ssPostInstall then exit;", step)

    def test_prefs_step_has_one_caller_and_uninstaller_unchanged(self):
        calls = [l.strip() for l in self.iss.splitlines() if "DeleteOldPrefs(" in l and "procedure" not in l]
        self.assertEqual(calls, ["DeleteOldPrefs(Dir, ThisPrefs);"])
        uninstall = block(self.iss, "procedure CurUninstallStepChanged", "\nend;")
        self.assertIn("DeleteOwnVars(Dir, '')", uninstall)
        self.assertNotIn("Prefs", uninstall)
        
    def test_grok_bot_options_stay_unchecked(self):
        for name in ('"grokbot"', '"grokbot\\local"', '"grokbot\\cloud"'):
            line = next(l for l in self.iss.splitlines() if l.startswith(f"Name: {name};"))
            self.assertRegex(line, r"Flags: [^;]*\bunchecked\b", name)

    def test_no_enum_in_the_plugin(self):
        for f in (ROOT / "src" / "AIBody").glob("*.cs"):
            text = re.sub(r"//.*|/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)
            self.assertIsNone(re.search(r"\benum\s+[A-Za-z_]", text), f.name)


if __name__ == "__main__":
    unittest.main()
