"""Version 73 (SOP-38): with the opt-in task grokbot\\local the setup starts Grok Bot before AIBody Companion.
The Inno Setup script cannot run here; these tests pin its structure (the Windows CI job builds and installs it)."""
from __future__ import annotations

import re
import unittest
from pathlib import Path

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
    """Version 74 replaced the v73 Pascal lookup (FindGrokBotExe / GrokBotFound / GrokBotExe) by AIBody Companion.exe
    --start-grok-bot (test_version74.GrokBotExe); what v73 introduced and still holds is pinned here."""

    def setUp(self):
        self.iss = ISS.read_text(encoding="utf-8")
        self.run = section(self.iss, "[Run]")
        self.grok = next(l for l in self.run if 'Description: "Start Grok Bot now (before AIBody Companion)"' in l)
        self.companion = next(l for l in self.run if 'Description: "Launch AIBody Companion now"' in l)

    def test_grok_bot_strictly_before_the_companion(self):
        self.assertEqual(self.run.index(self.grok) + 1, self.run.index(self.companion))
        self.assertEqual([l for l in self.run if "postinstall" in l], [self.grok, self.companion])
        self.assertIn("Tasks: grokbot" + chr(92) + "local;", self.grok)
        self.assertIn("AfterInstall: GrokBotStarted;", self.grok)
        self.assertIn("Sleep(2000)", block(self.iss, "procedure GrokBotStarted", "\nend;"))

    def test_grok_bot_tasks_stay_unchecked(self):
        bs = chr(92)
        for name in ('"grokbot"', '"grokbot' + bs + 'local"', '"grokbot' + bs + 'cloud"'):
            line = next(l for l in self.iss.splitlines() if l.startswith(f"Name: {name};"))
            self.assertRegex(line, r"Flags: [^;]*\bunchecked\b", name)

    def test_crlf_kept(self):
        raw = ISS.read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))


class Version73(unittest.TestCase):
    def test_version_73_history(self):
        notes = (ROOT / "docs" / "RELEASE_NOTES_V73.md").read_text(encoding="utf-8")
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
