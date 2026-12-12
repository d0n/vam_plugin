"""Windows launcher of the installed AIBody Companion (Don, 21.11.2026).

The installer ("AIBody Companion Setup.exe", Inno Setup around a PyInstaller build) puts "AIBody Companion.exe" into
%LOCALAPPDATA%\\Programs\\AIBody Companion with a Start menu entry. Starting it:

1. Single instance: a second start only shows the short note "already running" and ends.
2. Finds the VaM folder: first the remembered folder in launcher.json, which the installer writes from its wizard page
   "Your VaM folder" (Don, 21.11.2026 17:01: chosen during setup, prefilled by auto-detection, VaM.exe required), so
   the companion never has to sit inside the VaM folder; then a parent folder of the exe and common folders on every
   drive (X:\\VaM, X:\\Virt-A-Mate, X:\\Games\\VaM, ...); VaM has no installer, registry key or Steam entry to read.
   Only as the last fallback (no folder from setup, or VaM moved) it asks once with a folder picker and remembers it.
3. Runs the companion app (cli.main with --no-stdin --no-setup) in the background, shows a message box
   ("AIBody Companion is now running in the background") that stays until the user clicks OK (Don, 21.11.2026 17:19),
   and then puts an icon with Quit in the tray. Every note of the launcher is such an OK message box.

No console window (PyInstaller --windowed). Launcher settings and its own log live in %LOCALAPPDATA%\\AIBody Companion;
the companion's config.json and companion.log stay where they always were, under <VaM>\\Saves\\PluginData\\AIBody.
--selftest checks the bundled native parts (PortAudio via sounddevice, webrtcvad, tkinter, the tray) and runs the
companion for a few seconds against a temporary VaM folder; the CI build runs it on windows-latest.
"""
from __future__ import annotations

import argparse
import json
import os
import string
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

APP_NAME = "AIBody Companion"
MUTEX_NAME = "Local\\AIBodyCompanionSingleInstance"
SETTINGS_FILE = "launcher.json"
LAUNCHER_LOG = "launcher.log"
NOTE_SECONDS = 5
RUNNING_NOTE = ("AIBody Companion is now running in the background. The AIBody plugin in VaM connects to it by itself. "
                "Quit it from the tray icon. Click OK to close this message.")
ALREADY_NOTE = "AIBody Companion is already running in the background."
COMMON_SUBFOLDERS = ("VaM", "Virt-A-Mate", "VAM", "Games\\VaM", "Games\\Virt-A-Mate", "Program Files\\VaM",
                     "Program Files\\Virt-A-Mate")


# -- folders ---------------------------------------------------------------------------------------------------------

def data_dir(env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    base = env.get("LOCALAPPDATA") or env.get("APPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / APP_NAME


def looks_like_vam(path: Path | str | None) -> bool:
    if not path:
        return False
    p = Path(path)
    try:
        return (p / "VaM.exe").is_file() or ((p / "AddonPackages").is_dir() and (p / "Saves").is_dir())
    except OSError:
        return False


def parent_search(start: Path) -> Path | None:
    """The exe's own folder or one of its parents, when the companion is installed inside the VaM folder."""
    p = Path(start).resolve()
    for candidate in (p, *p.parents):
        if looks_like_vam(candidate):
            return candidate
    return None


def drive_roots() -> list[Path]:
    if os.name != "nt":
        return []
    return [Path(f"{letter}:\\") for letter in string.ascii_uppercase if Path(f"{letter}:\\").exists()]


def common_candidates(roots: Iterable[Path] | None = None, env: dict[str, str] | None = None) -> list[Path]:
    env = dict(os.environ) if env is None else env
    found: list[Path] = []
    for root in (drive_roots() if roots is None else roots):
        for sub in COMMON_SUBFOLDERS:
            found.append(Path(root) / Path(sub.replace("\\", os.sep)))
    home = env.get("USERPROFILE") or str(Path.home())
    for sub in ("VaM", "Desktop\\VaM", "Downloads\\VaM", "Games\\VaM"):
        found.append(Path(home) / Path(sub.replace("\\", os.sep)))
    return found


def load_settings(folder: Path) -> dict[str, Any]:
    try:
        # utf-8-sig: the installer writes launcher.json with a byte order mark (Inno Setup SaveStringsToUTF8File)
        data = json.loads((folder / SETTINGS_FILE).read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(folder: Path, data: dict[str, Any]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SETTINGS_FILE).write_text(json.dumps(data, indent=2), encoding="utf-8")


def detect_vam_root(exe_dir: Path, saved: str | None, candidates: Iterable[Path]) -> tuple[Path | None, str]:
    """Order: remembered folder, exe inside VaM, common folders. Returns (folder, how it was found)."""
    if saved and looks_like_vam(saved):
        return Path(saved), "remembered"
    inside = parent_search(exe_dir)
    if inside is not None:
        return inside, "the companion sits inside the VaM folder"
    for c in candidates:
        if looks_like_vam(c):
            return c, "found at a common place"
    return None, "not found"


# -- small windows ---------------------------------------------------------------------------------------------------

def show_note(text: str, seconds: int = NOTE_SECONDS) -> None:
    """A message box with an OK button that stays until the user confirms it (Don, 21.11.2026 17:19: no
    auto-closing note). `seconds` is ignored (kept for old callers). tkinter is part of the build."""
    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError:
        return
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)   # in front of other windows, so the box is seen
        try:
            messagebox.showinfo(APP_NAME, text, parent=root)   # blocks until OK
        finally:
            root.destroy()
    except Exception:  # noqa: BLE001 - a missing display must never stop the companion
        pass


def ask_yes_no(text: str) -> bool:
    """A Yes / No message box (version 43: the update notice). False when no display is available."""
    try:
        import tkinter as tk
        from tkinter import messagebox
    except ImportError:
        return False
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            return bool(messagebox.askyesno(APP_NAME, text, parent=root))
        finally:
            root.destroy()
    except Exception:  # noqa: BLE001
        return False


def start_update_check(settings: dict[str, Any]) -> Callable[[float], tuple[int, str] | None]:
    """Version 43 (Don 20:05): asks GitHub in the background at once; the returned function waits at most `wait`
    seconds for the answer (None = nothing newer, offline, switched off or still waiting)."""
    from . import __version__, update_check
    if not update_check.enabled(settings):
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} update check: off (launcher.json)", flush=True)
        return lambda wait: None
    box: dict[str, Any] = {}

    def run() -> None:
        box["latest"] = update_check.newer_release(__version__)
        latest = box["latest"]
        print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} update check: "
              + (f"version {latest[0]} available ({latest[1]})" if latest else "nothing newer (or offline)"), flush=True)

    worker = threading.Thread(target=run, name="update-check", daemon=True)
    worker.start()

    def result(wait: float) -> tuple[int, str] | None:
        worker.join(wait)
        return box.get("latest")
    return result


def offer_update(latest: tuple[int, str] | None) -> None:
    from . import __version__, update_check
    if latest and ask_yes_no(update_check.notice(__version__, latest)):
        try:
            import webbrowser
            webbrowser.open(latest[1])
        except Exception:  # noqa: BLE001
            pass


def ask_vam_folder() -> Path | None:
    """Folder picker, asked until a VaM folder is chosen or the user cancels."""
    try:
        import tkinter as tk
        from tkinter import filedialog, messagebox
    except ImportError:
        return None
    root = tk.Tk()
    root.withdraw()
    try:
        messagebox.showinfo(APP_NAME, "Please choose your VaM folder (the folder with VaM.exe). "
                                      "AIBody Companion remembers it.", parent=root)
        while True:
            chosen = filedialog.askdirectory(title="Choose your VaM folder (the folder with VaM.exe)", parent=root)
            if not chosen:
                return None
            if looks_like_vam(chosen):
                return Path(chosen)
            if not messagebox.askretrycancel(APP_NAME, f"{chosen} does not look like a VaM folder (no VaM.exe, no "
                                                       "AddonPackages and Saves). Choose again?", parent=root):
                return None
    finally:
        root.destroy()


# -- single instance -------------------------------------------------------------------------------------------------

class SingleInstance:
    """Windows: a named mutex. Elsewhere (tests): an exclusive lock file."""

    def __init__(self, name: str = MUTEX_NAME, lock_dir: Path | None = None):
        self.name = name
        self._handle: Any = None
        self._lock_path: Path | None = None
        self._lock_dir = lock_dir

    def acquire(self) -> bool:
        if os.name == "nt" and self._lock_dir is None:
            import ctypes
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            self._handle = kernel32.CreateMutexW(None, False, self.name)
            return bool(self._handle) and kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS
        folder = self._lock_dir or Path(tempfile.gettempdir())
        self._lock_path = folder / (self.name.replace("\\", "_") + ".lock")
        try:
            fd = os.open(self._lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True

    def release(self) -> None:
        if self._lock_path is not None:
            try:
                self._lock_path.unlink()
            except OSError:
                pass


# -- tray ------------------------------------------------------------------------------------------------------------

def tray_image() -> Any:
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=(40, 140, 220, 255))
    d.ellipse((22, 14, 42, 34), fill=(255, 255, 255, 255))
    d.rectangle((20, 36, 44, 52), fill=(255, 255, 255, 255))
    return img


def run_tray(on_quit: Callable[[], None], log_folder: Path | None) -> bool:
    """Blocks until Quit. False if the tray is not available (the caller then simply waits)."""
    try:
        import pystray
    except Exception:  # noqa: BLE001
        return False

    def open_logs(icon: Any, item: Any) -> None:
        if log_folder is not None and os.name == "nt":
            os.startfile(str(log_folder))  # type: ignore[attr-defined]

    def quit_app(icon: Any, item: Any) -> None:
        icon.stop()
        on_quit()

    menu = pystray.Menu(pystray.MenuItem(f"{APP_NAME} is running", None, enabled=False),
                        pystray.MenuItem("Open log folder", open_logs),
                        pystray.MenuItem("Quit", quit_app))
    icon = pystray.Icon("AIBodyCompanion", tray_image(), APP_NAME, menu)
    add_close_handlers(icon, on_quit)
    icon.run()
    return True


# Window messages (winuser.h). Version 44 (Don 21:01): pystray's hidden tray windows answer every message they do not
# know with 0 - for WM_QUERYENDSESSION that means "refuse", so the setup's Restart Manager (and Windows logoff) could
# not close the app and the v43 setup looped on its file-in-use dialog. Now: allow, and quit on WM_ENDSESSION/WM_CLOSE.
WM_CLOSE = 0x0010
WM_QUERYENDSESSION = 0x0011
WM_ENDSESSION = 0x0016


def add_close_handlers(icon: Any, on_quit: Callable[[], None]) -> bool:
    """Adds the three handlers to pystray's private message table (pystray 0.19.5 on Windows: icon._message_handlers,
    a dict message -> handler(wparam, lparam)). False when that table is missing (other pystray version or backend)."""
    handlers = getattr(icon, "_message_handlers", None)
    if not isinstance(handlers, dict):
        return False

    def query_end(wparam: int, lparam: int) -> int:
        return 1                                   # TRUE: we may be closed

    def end_session(wparam: int, lparam: int) -> int:
        if wparam:                                 # the session (or Restart Manager) really ends us
            on_quit()
        return 0

    def close(wparam: int, lparam: int) -> int:
        on_quit()
        return 0

    handlers[WM_QUERYENDSESSION] = query_end
    handlers[WM_ENDSESSION] = end_session
    handlers[WM_CLOSE] = close
    return True


# -- self-test -------------------------------------------------------------------------------------------------------

def selftest(out: Path | None, run_seconds: float = 6.0) -> int:
    from . import __version__
    # version 44: "version" lets the CI check that a reinstall really replaced the installed copy
    report: dict[str, Any] = {"version": __version__, "frozen": bool(getattr(sys, "frozen", False)), "python": sys.version,
                              "checks": {}}
    checks = report["checks"]

    def check(name: str, fn: Callable[[], Any], required: bool = True) -> None:
        try:
            checks[name] = {"ok": True, "required": required, "detail": str(fn())[:300]}
        except Exception as e:  # noqa: BLE001
            checks[name] = {"ok": False, "required": required, "detail": f"{type(e).__name__}: {e}"[:300]}

    def portaudio() -> str:
        import sounddevice as sd
        return f"sounddevice {sd.__version__}, PortAudio {sd.get_portaudio_version()[1]}, {len(sd.query_devices())} devices"

    def webrtc() -> str:
        import webrtcvad
        vad = webrtcvad.Vad(2)
        return f"speech in silence: {vad.is_speech(bytes(320), 16000)}"

    def tk_check() -> str:
        import tkinter
        return f"Tk {tkinter.TkVersion}"

    def tray() -> str:
        import pystray  # noqa: F401
        return f"tray image {tray_image().size}"

    def companion_run() -> str:
        from . import cli
        # the companion keeps its log open: on Windows the folder cannot be removed while it runs
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp) / "VaM"
            (root / "AddonPackages").mkdir(parents=True)
            (root / "Saves").mkdir()
            t = threading.Thread(target=cli.main, args=(["--vam-root", str(root), "--no-mic", "--no-stdin",
                                                         "--no-setup"],), daemon=True)
            t.start()
            time.sleep(run_seconds)
            log = root / "Saves" / "PluginData" / "AIBody" / "logs" / "companion.log"
            if not log.is_file():
                raise RuntimeError("companion.log was not written")
            text = log.read_text(encoding="utf-8", errors="replace")
            if " ERROR " in text or "Traceback" in text:
                raise RuntimeError("errors in companion.log: " + text[-400:])
            if not t.is_alive():
                raise RuntimeError("the companion stopped by itself")
            return f"companion ran {run_seconds:.0f} s, {len(text.splitlines())} log lines"

    check("portaudio (sounddevice)", portaudio)
    check("webrtcvad", webrtc)
    check("tkinter", tk_check)
    check("tray (pystray, Pillow)", tray)
    check("companion run", companion_run)
    report["ok"] = all(c["ok"] for c in checks.values() if c["required"])
    text = json.dumps(report, indent=2)
    if out is not None:
        out.write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        print(text, flush=True)
    return 0 if report["ok"] else 1


# -- main ------------------------------------------------------------------------------------------------------------

def exe_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def redirect_output(folder: Path) -> None:
    """A windowed exe has no console: print() and the console log handler write into launcher.log instead."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        stream = open(folder / LAUNCHER_LOG, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    except OSError:
        return
    if sys.stdout is None or getattr(sys, "frozen", False):
        sys.stdout = stream
    if sys.stderr is None or getattr(sys, "frozen", False):
        sys.stderr = stream


def check_vam_root(folder: Path, out: Path | None) -> int:
    """--check-vam-root (CI after a silent install with /VAMDIR=): the folder from launcher.json / detection, no picker."""
    settings = load_settings(folder)
    root, how = detect_vam_root(exe_dir(), settings.get("vam_root"), common_candidates())
    report = {"vam_root": str(root) if root else None, "how": how, "settings_file": str(folder / SETTINGS_FILE),
              "set_by": settings.get("vam_root_set_by")}
    text = json.dumps(report, indent=2)
    if out is not None:
        out.write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        print(text, flush=True)
    return 0 if root else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog=APP_NAME)
    p.add_argument("--selftest", action="store_true", help="check the bundled parts and exit (0 = ok)")
    p.add_argument("--selftest-out", type=Path, help="write the self-test report to this file")
    p.add_argument("--vam-root", dest="vam_root", help="use this VaM folder (and remember it)")
    p.add_argument("--choose-vam-folder", action="store_true", help="ask for the VaM folder again")
    p.add_argument("--check-vam-root", action="store_true",
                   help="print the VaM folder the app would use (no picker, nothing started) and exit (0 = found)")
    p.add_argument("--setup-grok-bot", dest="setup_grok_bot", choices=("local", "cloud"),
                   help="version 61, called by the setup's opt-in task only: install Grok Bot (local) or nothing (cloud)")
    p.add_argument("--start-grok-bot", dest="start_grok_bot", action="store_true",
                   help="version 74, called by the setup's 'Start Grok Bot now': find Grok Bot (config.json "
                        "ai.grok_bot_exe_path, PATH, uninstall entry, LOCALAPPDATA Programs) and start it, then exit")
    args = p.parse_args(argv)
    folder = data_dir()
    if args.start_grok_bot:
        if not (args.vam_root and looks_like_vam(args.vam_root)):
            return 1
        from . import grok_bot_setup
        return grok_bot_setup.start_grok_bot(args.vam_root)
    if args.setup_grok_bot:
        if not (args.vam_root and looks_like_vam(args.vam_root)):
            return 1
        from . import grok_bot_setup
        return grok_bot_setup.run_setup(args.setup_grok_bot, args.vam_root)
    if args.selftest:
        code = selftest(args.selftest_out)
        os._exit(code)  # the companion thread of the self-test is still running
    if args.check_vam_root:
        code = check_vam_root(folder, args.selftest_out)
        os._exit(code)
    redirect_output(folder)
    instance = SingleInstance()
    if not instance.acquire():
        show_note(ALREADY_NOTE)
        return 0
    settings = load_settings(folder)
    update = start_update_check(settings)
    if args.vam_root and looks_like_vam(args.vam_root):
        root, how = Path(args.vam_root), "given on the command line"
    elif args.choose_vam_folder:
        root, how = None, "asked"
    else:
        root, how = detect_vam_root(exe_dir(), settings.get("vam_root"), common_candidates())
    if root is None:
        root = ask_vam_folder()
        how = "chosen in the folder picker"
    if root is None:
        show_note("AIBody Companion needs your VaM folder (the folder with VaM.exe). Start it again from the Start menu "
                  "and choose the folder.", seconds=15)
        return 1
    settings["vam_root"] = str(root)
    save_settings(folder, settings)
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} VaM folder {root} ({how})", flush=True)

    from . import cli
    result: dict[str, int] = {}

    def run_companion() -> None:
        try:
            result["code"] = cli.main(["--vam-root", str(root), "--no-stdin", "--no-setup"])
        except BaseException as e:  # noqa: BLE001
            print(f"companion stopped: {e!r}", flush=True)
            result["code"] = 1

    worker = threading.Thread(target=run_companion, name="companion", daemon=True)
    worker.start()
    threading.Thread(target=show_note, args=(RUNNING_NOTE,), daemon=True).start() if os.name != "nt" else show_note(
        RUNNING_NOTE)
    if os.name == "nt":
        offer_update(update(3.0))   # on the main thread, after the OK of the running note (tkinter is not thread-safe)

    def quit_all() -> None:
        instance.release()
        os._exit(0)

    def watch() -> None:
        worker.join()
        show_note(f"AIBody Companion stopped (code {result.get('code')}). See {root}\\Saves\\PluginData\\AIBody\\logs"
                  "\\companion.log.", seconds=15)
        quit_all()

    threading.Thread(target=watch, daemon=True).start()
    if not run_tray(quit_all, root / "Saves" / "PluginData" / "AIBody" / "logs"):
        worker.join()
    quit_all()
    return 0
