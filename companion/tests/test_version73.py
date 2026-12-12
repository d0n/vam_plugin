"""Version 73 (SOP-38): with the opt-in task grokbot\\local the setup starts Grok Bot before AIBody Companion.
The Inno Setup script cannot run here; these tests pin its structure (the Windows CI job builds and installs it)."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from aibody_companion import __version__

ROOT = Path(__file__).resolve().parents[2]
ISS = ROOT / "packaging" / "companion" / "AIBodyCompanion.iss"


def section(text: str, name: str) -> list[str]:
    lines = text.splitlines()
    i = lines.index(name)
    out = []
    for line in lines[i + 1:]:
        if line.startswith("["):
            break
        if line.strip() and not line.startswith(";"):
            out.append(line)
    return out


def block(text: str, start: str, end: str) -> str:
    i = text.index(start)
    return text[i:text.index(end, i)]


class GrokBotAutoStart(unittest.TestCase):
    def setUp(self):
        self.iss = ISS.read_text(encoding="utf-8")
        self.run = section(self.iss, "[Run]")
        self.grok = next(l for l in self.run if l.startswith('Filename: "{code:GrokBotExe}"'))
        self.companion = next(l for l in self.run if 'Description: "Launch AIBody Companion now"' in l)

    def test_grok_bot_entry_is_conditional(self):
        self.assertIn("Tasks: grokbot" + chr(92) + "local;", self.grok)
        self.assertIn("Check: GrokBotFound;", self.grok)
        self.assertIn("AfterInstall: GrokBotStarted;", self.grok)
        flags = self.grok.split("Flags:")[1].split()
        self.assertEqual(sorted(flags), ["nowait", "postinstall", "skipifsilent"])   # never waits for Grok Bot to exit
        self.assertNotIn("waituntilterminated", self.grok)

    def test_grok_bot_strictly_before_the_companion(self):
        gi, ci = self.run.index(self.grok), self.run.index(self.companion)
        self.assertEqual(gi + 1, ci)
        # every other post-install entry (only the companion) comes after Grok Bot
        post = [l for l in self.run if "postinstall" in l]
        self.assertEqual(post, [self.grok, self.companion])
        # the Grok Bot install step itself (not post-install) still runs earlier, during the install
        local = next(l for l in self.run if "--setup-grok-bot local" in l)
        self.assertLess(self.run.index(local), gi)

    def test_unchecked_path_unchanged(self):
        self.assertEqual(self.companion, 'Filename: "{app}' + chr(92) + 'AIBody Companion.exe"; Description: '
                         '"Launch AIBody Companion now"; Flags: nowait postinstall skipifsilent')
        self.assertNotIn("Tasks:", self.companion)
        self.assertNotIn("Check:", self.companion)
        self.assertNotIn("BeforeInstall", self.companion)
        # the new code is reached only from the Grok Bot entry
        for name in ("GrokBotFound", "GrokBotExe", "GrokBotStarted"):
            users = [l for l in self.iss.splitlines() if re.search(r"\b" + name + r"\b", l) and not l.lstrip().startswith(("function", "procedure", "{"))
                     and "Log(" not in l and ":=" not in l and not l.lstrip().startswith(";")]
            self.assertTrue(all(l == self.grok for l in users), (name, users))
        cur = block(self.iss, "procedure CurStepChanged", "\nend;")
        self.assertNotIn("GrokBot", cur)

    def test_lookup_is_read_only_and_never_fails(self):
        find = block(self.iss, "function FindGrokBotExe", "{ Version 73: [Run] Check")
        self.assertIn("RegGetSubkeyNames(HKCU,", find)
        self.assertIn("'DisplayIcon'", find)
        self.assertIn("'InstallLocation'", find)
        self.assertIn(chr(92) + "Programs" + chr(92) + "Grok Bot" + chr(92) + "Grok Bot.exe", find)
        for bad in ("RegWrite", "DeleteFile", "Exec(", "ShellExec(", "SaveString"):
            self.assertNotIn(bad, find)
        found = block(self.iss, "function GrokBotFound", "{ Version 73: [Run] Filename")
        self.assertIn("try", found)
        self.assertIn("except", found)
        self.assertIn("Log('Grok Bot: not found", found)
        started = block(self.iss, "procedure GrokBotStarted", "\nend;")
        self.assertIn("Log('Grok Bot: started ", started)
        self.assertIn("Sleep(2000)", started)
        icon = block(self.iss, "function ExeFromIcon", "\nend;")
        self.assertIn("'uninstall'", icon)   # never start the uninstaller

    def test_grok_bot_tasks_stay_unchecked(self):
        bs = chr(92)
        for name in ('"grokbot"', '"grokbot' + bs + 'local"', '"grokbot' + bs + 'cloud"'):
            line = next(l for l in self.iss.splitlines() if l.startswith(f"Name: {name};"))
            self.assertRegex(line, r"Flags: [^;]*\bunchecked\b", name)

    def test_crlf_kept(self):
        raw = ISS.read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))


class Version73(unittest.TestCase):
    def test_version_73_everywhere(self):
        self.assertEqual(__version__, "73")
        self.assertIn('PluginVersion = "73"', (ROOT / "src" / "AIBody" / "AIBody.cs").read_text(encoding="utf-8"))
        self.assertIn('version = "73"', (ROOT / "companion" / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((ROOT / "packaging" / "AIBody.json").read_text(encoding="utf-8"))["version"], 73)
        self.assertIn("d0n.AIBody.73:", (ROOT / "examples" / "scenes" / "AI-Buddy.json").read_text(encoding="utf-8"))
        self.assertIn("Status: version 73, package", (ROOT / "README.md").read_text(encoding="utf-8"))
        notes = (ROOT / "docs" / "RELEASE_NOTES_NEXT.md").read_text(encoding="utf-8")
        for s in ("Release notes of version 73", "Start Grok Bot now", "T131"):
            self.assertIn(s, notes)
        self.assertIn("## T131", (ROOT / "docs" / "TEST_PROTOCOL.md").read_text(encoding="utf-8"))
        self.assertIn("(version 73, release;", (ROOT / "docs" / "SPEC.md").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "docs" / "RELEASE_NOTES_V72.md").exists())

    def test_no_enum_and_no_idleposer_in_the_plugin(self):
        for f in (ROOT / "src" / "AIBody").glob("*.cs"):
            text = re.sub(r"//.*|/\*.*?\*/", "", f.read_text(encoding="utf-8"), flags=re.S)
            self.assertIsNone(re.search(r"\benum\s+[A-Za-z_]", text), f.name)
            self.assertNotIn("IdlePoser", text, f.name)


if __name__ == "__main__":
    unittest.main()
