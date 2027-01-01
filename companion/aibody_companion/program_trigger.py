"""Version 76: generic program start through a file trigger (the VaM sandbox forbids the plugin to start programs).

The plugin (action / button "Start program") writes an EMPTY file 'start_program-<ProgramName>.<anything>' into
'<VaM>/Saves/PluginData/AIBody/triggers/'. AIBody Companion polls that folder about once a second, takes the program
name from the file name (the text after 'start_program-'; the last extension is ignored, so 'start_program-notepad',
'start_program-notepad.trigger' and 'start_program-notepad.exe.trigger' mean 'notepad' / 'notepad' / 'notepad.exe'),
looks the program up and starts it without waiting. The trigger file is ALWAYS deleted afterwards, also when the
program was not found or could not be started (a warning is logged then). There is no whitelist (Don's decision): any
program the lookup finds is started.

Lookup order (the first hit wins):
  1. PATH (shutil.which; on Windows PATHEXT adds .exe, .bat, .cmd ...),
  2. Windows "App Paths" registry entries (HKCU, then HKLM:
     Software\Microsoft\Windows\CurrentVersion\App Paths\<name>.exe, default value),
  3. the AIBody Companion folder (where the companion's exe / package lives),
  4. the VaM folder itself.
In 3. and 4. the name is tried as given and with each PATHEXT extension plus .lnk.

Dead companion: nobody watches the folder; the restart of the companion itself is the job of --watchdog
(restart_request). A trigger written meanwhile is carried out once the companion runs again.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

TRIGGER_SUBDIR = Path("Saves") / "PluginData" / "AIBody" / "triggers"
PREFIX = "start_program-"
POLL_EVERY_S = 1.0
MAX_PER_POLL = 16  # a flood of trigger files is worked off over several polls
APP_PATHS_KEY = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD"
BAD_CHARS = set('/\\:*?"<>|')


def trigger_folder(vam_root: str | Path) -> Path:
    return Path(vam_root) / TRIGGER_SUBDIR


def program_name(filename: str) -> str | None:
    """The program name of a trigger file name, or None when it is no start_program trigger. '' = a trigger without a
    usable name (it is deleted with a warning)."""
    if not filename.lower().startswith(PREFIX):
        return None
    rest = filename[len(PREFIX):]
    stem, dot, _ext = rest.rpartition(".")
    name = (stem if dot and stem else rest).strip()
    if name in (".", "..") or any(c in BAD_CHARS or ord(c) < 32 for c in name):
        return ""
    return name


def app_paths_lookup(name: str) -> str:
    """Windows App Paths (HKCU, then HKLM) for name / name.exe; '' when not found or not on Windows."""
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return ""
    exe = name if name.lower().endswith(".exe") else name + ".exe"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, APP_PATHS_KEY + "\\" + exe) as key:
                value, _kind = winreg.QueryValueEx(key, "")
        except OSError:
            continue
        path = os.path.expandvars(str(value or "").strip().strip('"'))
        if path and os.path.isfile(path):
            return path
    return ""


def companion_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_program(name: str, *, vam_root: str | Path | None, folders: list[Path] | None = None,
                 which: Callable[[str], str | None] = shutil.which, app_paths: Callable[[str], str] = app_paths_lookup,
                 is_file: Callable[[str], bool] = os.path.isfile, pathext: str | None = None) -> tuple[str, str]:
    """Returns (path, where) or ('', '') - see the module doc for the order."""
    if not name:
        return "", ""
    found = which(name)
    if found:
        return found, "PATH"
    try:
        found = app_paths(name)
    except Exception:  # noqa: BLE001 - a lookup must never fail the caller
        found = ""
    if found:
        return found, "App Paths"
    exts = [e for e in (pathext if pathext is not None else os.environ.get("PATHEXT", DEFAULT_PATHEXT)).split(";") if e]
    exts.append(".lnk")
    places = list(folders) if folders is not None else [companion_dir()]
    if folders is None and vam_root:
        places.append(Path(vam_root))
    for folder in places:
        for candidate in [name] + [name + e.lower() for e in exts]:
            path = os.path.join(str(folder), candidate)
            if is_file(path):
                return path, f"folder {folder}"
    return "", ""


def start_program(path: str, *, popen: Callable[..., Any] = subprocess.Popen,
                  startfile: Callable[[str], Any] | None = None) -> None:
    """Starts without waiting. .exe/.com/.bat/.cmd through Popen (detached), anything else (.lnk ...) through the
    Windows shell (os.startfile) when available. Raises OSError when it fails."""
    ext = os.path.splitext(path)[1].lower()
    if startfile is None:
        startfile = getattr(os, "startfile", None)
    if ext in ("", ".exe", ".com", ".bat", ".cmd") or startfile is None:
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        popen([path], cwd=os.path.dirname(path) or None, close_fds=True, creationflags=flags)
    else:
        startfile(path)


class ProgramTriggers:
    """Polls the trigger folder (poll()), starts the named programs and always deletes the trigger files."""

    def __init__(self, vam_root: str | Path, *, clock: Callable[[], float] = time.monotonic,
                 finder: Callable[[str], tuple[str, str]] | None = None,
                 starter: Callable[[str], None] = start_program, every_s: float = POLL_EVERY_S):
        self.vam_root = Path(vam_root)
        self.folder = trigger_folder(vam_root)
        self.clock = clock
        self.finder = finder or (lambda name: find_program(name, vam_root=self.vam_root))
        self.starter = starter
        self.every_s = every_s
        self._last = -1e9
        self._stuck: set[tuple[str, float]] = set()  # trigger files that could not be deleted (never run twice)
        self.results: list[tuple[str, str]] = []  # (program name, outcome) of the last poll, for tests / the log

    def tick(self) -> list[tuple[str, str]]:
        now = self.clock()
        if now - self._last < self.every_s:
            return []
        self._last = now
        return self.poll()

    def poll(self) -> list[tuple[str, str]]:
        self.results = []
        try:
            files = sorted(p for p in self.folder.iterdir() if p.is_file())
        except OSError:
            return self.results  # no folder yet: nothing was triggered
        done = 0
        for path in files:
            name = program_name(path.name)
            if name is None:
                continue
            try:
                key = (str(path), path.stat().st_mtime)
            except OSError:
                continue
            if key in self._stuck:
                continue
            if done >= MAX_PER_POLL:
                break
            done += 1
            try:
                outcome = self._run(name, path.name)
            finally:
                if not self._delete(path):
                    self._stuck.add(key)
            self.results.append((name, outcome))
        return self.results

    def _run(self, name: str, filename: str) -> str:
        if not name:
            log.warning("Start program: trigger %s has no usable program name; deleted", filename)
            return "no name"
        try:
            exe, where = self.finder(name)
        except Exception as e:  # noqa: BLE001
            exe, where = "", ""
            log.warning("Start program: looking up %r failed: %s", name, e)
        if not exe:
            log.warning("Start program: %r not found (searched PATH, App Paths, the AIBody Companion folder and the "
                        "VaM folder); trigger %s deleted", name, filename)
            return "not found"
        try:
            self.starter(exe)
        except Exception as e:  # noqa: BLE001 - one bad program must not stop the companion
            log.warning("Start program: starting %s failed: %s; trigger %s deleted", exe, e, filename)
            return "failed"
        log.info("Start program: started %s (found in %s) for trigger %s", exe, where, filename)
        return "started"

    def _delete(self, path: Path) -> bool:
        try:
            path.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError as e:
            log.warning("Start program: trigger %s could not be deleted (%s); it is not run again", path.name, e)
            return False
