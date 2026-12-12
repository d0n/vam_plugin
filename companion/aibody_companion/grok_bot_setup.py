"""Optional Grok Bot install from the AIBody setup (version 61; opt-in, never part of the default install).

The setup (packaging/companion/AIBodyCompanion.iss) offers an UNCHECKED task "Grok Bot (optional)" with two choices:

  * local: install the Grok Bot desktop app on this computer and switch AIBody to the Grok Bot bridge. The setup runs
    ``AIBody Companion.exe --setup-grok-bot local --vam-root <VaM>``, which calls install_local() below:
      1. reads the official release feed https://api2.cursor.sh/updates/api/download/stable/<platform>/sand
         (docs.x.ai/grok-bot/deployment: Windows x64 = win32-x64-user, Arm64 = win32-arm64-user) and takes its
         ``downloadUrl`` (only https://downloads.cursor.com/... *.exe is accepted);
      2. downloads that Setup .exe into the temp folder and runs it silently with ``/S`` (per-user install into
         %LOCALAPPDATA%\\Programs, no admin rights, exactly as the deployment docs describe);
      3. writes config.json ``ai.driver = "grok_bot"`` and ``remote.enabled = true`` (the bridge; the app creates the
         token on its next start). Everything else in config.json stays as it is.
  * cloud: install nothing more; AIBody keeps the direct method, which already uses Grok's cloud (the xAI API).

What a setup cannot do (Grok Bot has no scripted configuration for single users): sign in with the Cursor account
(browser), allow local execution on this computer (Settings > Computer, or "always allow" on the first command) and the
user's own auto-review rules. The setup's last page says so. A failed download or install never fails the AIBody
setup: the result is written to <VaM>/Saves/PluginData/AIBody/logs/grok_bot_setup.log and the direct method stays.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

FEED_URL = "https://api2.cursor.sh/updates/api/download/stable/{platform}/sand"
DOWNLOAD_HOST = "downloads.cursor.com"
PLATFORMS = {"amd64": "win32-x64-user", "x86_64": "win32-x64-user", "arm64": "win32-arm64-user", "aarch64": "win32-arm64-user"}
TIMEOUT_S = 60.0
INSTALL_TIMEOUT_S = 900.0
MAX_FEED_BYTES = 64 * 1024
MAX_INSTALLER_BYTES = 1024 * 1024 * 1024
MANUAL_STEPS = (
    "Open Grok Bot and sign in with your Cursor account (in the browser).",
    "Allow local execution on this computer (Settings > Computer, or 'always allow' on the first command).",
    "Ask Grok Bot to read docs/GROK_BOT_BRIDGE.md of AIBody: it explains the bridge (127.0.0.1, token in config.json).",
)


class SetupError(RuntimeError):
    pass


def windows_platform(machine: str | None = None) -> str:
    key = (machine if machine is not None else platform.machine()).strip().lower()
    return PLATFORMS.get(key, "win32-x64-user")


def _fetch(url: str, limit: int, opener: Callable[..., Any]) -> bytes:
    request = Request(url, headers={"User-Agent": "AIBody-Companion-Setup"})
    with opener(request, timeout=TIMEOUT_S) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise SetupError(f"{url}: answer larger than {limit} bytes")
    return data


def installer_url(feed: bytes) -> tuple[str, str]:
    """(downloadUrl, version) from the release feed; only an https .exe on downloads.cursor.com is accepted."""
    try:
        data = json.loads(feed.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise SetupError(f"the Grok Bot release feed is not JSON ({e})") from None
    if not isinstance(data, dict):
        raise SetupError("the Grok Bot release feed is not a JSON object")
    url = str(data.get("downloadUrl") or "")
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != DOWNLOAD_HOST or not parts.path.lower().endswith(".exe"):
        raise SetupError(f"unexpected Grok Bot download URL in the feed: {url!r}")
    return url, str(data.get("version") or "")


def enable_bridge(config_path: Path) -> None:
    """config.json: ai.driver = grok_bot, remote.enabled = true; the rest unchanged (atomic write)."""
    config_path = Path(config_path)
    data: dict[str, Any] = {}
    if config_path.is_file():
        try:
            loaded = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise SetupError(f"{config_path} is not readable JSON ({e}); not changed") from None
        if not isinstance(loaded, dict):
            raise SetupError(f"{config_path} is not a JSON object; not changed")
        data = loaded
    else:
        from . import settings_file
        data = settings_file.defaults()
    ai = data.get("ai") if isinstance(data.get("ai"), dict) else {}
    ai["driver"] = "grok_bot"
    data["ai"] = ai
    remote = data.get("remote") if isinstance(data.get("remote"), dict) else {}
    remote["enabled"] = True
    remote.setdefault("http_port", 38438)
    remote.setdefault("osc_port", 0)
    remote.setdefault("token", "")
    data["remote"] = remote
    config_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = config_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, config_path)


def install_local(vam_root: str | Path, opener: Callable[..., Any] = urlopen,
                  run: Callable[..., Any] = subprocess.run, machine: str | None = None,
                  temp_dir: str | Path | None = None) -> list[str]:
    """Downloads and silently installs Grok Bot, then switches AIBody to the bridge. Returns log lines; raises SetupError."""
    lines: list[str] = []
    feed_url = FEED_URL.format(platform=windows_platform(machine))
    url, version = installer_url(_fetch(feed_url, MAX_FEED_BYTES, opener))
    lines.append(f"Grok Bot {version or '(version not given)'}: {url}")
    folder = Path(temp_dir) if temp_dir else Path(tempfile.mkdtemp(prefix="aibody-grokbot-"))
    target = folder / Path(urlsplit(url).path).name
    target.write_bytes(_fetch(url, MAX_INSTALLER_BYTES, opener))
    lines.append(f"downloaded {target} ({target.stat().st_size} bytes)")
    result = run([str(target), "/S"], timeout=INSTALL_TIMEOUT_S, check=False)
    code = getattr(result, "returncode", 0)
    if code != 0:
        raise SetupError(f"the Grok Bot installer ended with code {code}")
    lines.append("Grok Bot installed (silent, per user)")
    exe, notes = find_grok_bot_exe()   # version 74: say clearly when the exe cannot be found afterwards
    lines.append(f"Grok Bot exe: {exe}" if exe else notes[-1])
    from . import settings_file
    path = settings_file.settings_path(vam_root)
    enable_bridge(path)
    lines.append(f"{path}: ai.driver = grok_bot, remote.enabled = true (back to the direct method: ai.driver = direct)")
    lines += ["Still to do by hand: " + step for step in MANUAL_STEPS]
    return lines


# ---- version 74 (SOP-39): find and start the Grok Bot exe -----------------------------------------------------------
EXE_NAME = "Grok Bot.exe"
PATH_NAMES = ("Grok Bot", "grok-bot", "GrokBot")          # shutil.which adds .exe on Windows (PATHEXT)
PROGRAM_DIRS = ("Grok Bot", "grok-bot", "GrokBot")        # under LOCALAPPDATA/Programs (per-user install)
CONFIG_KEY = "grok_bot_exe_path"                          # config.json ai.grok_bot_exe_path
NOT_FOUND_MESSAGE = ("Grok Bot executable not found. The Grok Bot installation may have failed, or Grok Bot is not in "
                     "PATH. Fix: add the Grok Bot folder to PATH, or set ai.grok_bot_exe_path in config.json to the full "
                     "path of 'Grok Bot.exe'.")
UNINSTALL_KEY = chr(92).join(("Software", "Microsoft", "Windows", "CurrentVersion", "Uninstall"))


def configured_exe_path(config: Any) -> str:
    """config.json ai.grok_bot_exe_path ('' = not set)."""
    ai = config.get("ai") if isinstance(config, dict) else None
    value = ai.get(CONFIG_KEY) if isinstance(ai, dict) else None
    return value.strip() if isinstance(value, str) else ""


def _exe_from_icon(icon: str) -> str:
    s = str(icon or "").replace('"', "").strip()
    pos = s.lower().find(".exe")
    if pos < 0:
        return ""
    s = s[:pos + 4]
    return s if "uninstall" not in Path(s).name.lower() and os.path.isfile(s) else ""


def registry_exe() -> str:
    """The per-user uninstall entry whose DisplayName starts with 'Grok Bot' (DisplayIcon, else InstallLocation);
    '' when there is none or this is not Windows. Read-only."""
    try:
        import winreg  # type: ignore[import-not-found]
    except ImportError:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                with winreg.OpenKey(root, winreg.EnumKey(root, i)) as key:
                    def value(v: str) -> str:
                        try:
                            return str(winreg.QueryValueEx(key, v)[0] or "")
                        except OSError:
                            return ""
                    if not value("DisplayName").strip().lower().startswith("grok bot"):
                        continue
                    found = _exe_from_icon(value("DisplayIcon"))
                    loc = value("InstallLocation").strip()
                    if not found and loc and os.path.isfile(os.path.join(loc, EXE_NAME)):
                        found = os.path.join(loc, EXE_NAME)
                    if found:
                        return found
    except OSError:
        return ""
    return ""


def find_grok_bot_exe(configured: str = "", *, which: Callable[[str], str | None] = shutil.which,
                      env: Any = None, registry: Callable[[], str] = registry_exe,
                      is_file: Callable[[str], bool] = os.path.isfile) -> tuple[str, list[str]]:
    """Returns (exe path or '', notes). Order: 1. the configured path (ai.grok_bot_exe_path; a folder means its
    'Grok Bot.exe'), 2. PATH (shutil.which), 3. the per-user uninstall entry, 4. LOCALAPPDATA/Programs/<Grok Bot>."""
    env = os.environ if env is None else env
    notes: list[str] = []
    if configured:
        path = os.path.expandvars(os.path.expanduser(configured))
        for candidate in (path, os.path.join(path, EXE_NAME)):
            if is_file(candidate):
                return candidate, notes + [f"Grok Bot: configured path {candidate}"]
        notes.append(f"Grok Bot: the configured ai.grok_bot_exe_path {configured!r} does not exist; trying PATH")
    for name in PATH_NAMES:
        found = which(name)
        if found:
            return found, notes + [f"Grok Bot: found in PATH: {found}"]
    try:
        found = registry()
    except Exception:  # noqa: BLE001 - a lookup must never fail the caller
        found = ""
    if found:
        return found, notes + [f"Grok Bot: found through the uninstall entry: {found}"]
    local = env.get("LOCALAPPDATA", "")
    if local:
        for folder in PROGRAM_DIRS:
            candidate = os.path.join(local, "Programs", folder, EXE_NAME)
            if is_file(candidate):
                return candidate, notes + [f"Grok Bot: found {candidate}"]
    return "", notes + ["Grok Bot: " + NOT_FOUND_MESSAGE]


def _show_error(text: str) -> None:
    """A message box on Windows (the setup runs this step hidden); elsewhere nothing (the log has it)."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "AIBody: Grok Bot", 0x30)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass


def start_grok_bot(vam_root: str | Path, *, popen: Callable[..., Any] = subprocess.Popen,
                   show_error: Callable[[str], None] = _show_error, **find_kwargs: Any) -> int:
    """Entry of --start-grok-bot (the setup's 'Start Grok Bot now'): finds the exe (find_grok_bot_exe with config.json
    ai.grok_bot_exe_path) and starts it without waiting. Never raises; 0 = started, 1 = not found / failed (a clear
    message is written to grok_bot_setup.log and shown)."""
    from . import settings_file
    configured = ""
    try:
        path = Path(settings_file.settings_path(vam_root))
        if path.is_file():
            configured = configured_exe_path(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        configured = ""
    exe, lines = find_grok_bot_exe(configured, **find_kwargs)
    code = 1
    if exe:
        try:
            flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            popen([exe], cwd=os.path.dirname(exe) or None, close_fds=True, creationflags=flags)
            lines.append(f"Grok Bot: started {exe} (not waiting for it)")
            code = 0
        except OSError as e:
            lines.append(f"Grok Bot: starting {exe} failed ({e}). " + NOT_FOUND_MESSAGE)
    if code != 0:
        show_error(lines[-1].removeprefix("Grok Bot: "))
    write_log(vam_root, lines)
    return code


def write_log(vam_root: str | Path, lines: list[str]) -> None:
    log_path = Path(vam_root) / "Saves" / "PluginData" / "AIBody" / "logs" / "grok_bot_setup.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            for line in lines:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S') + " " + line + chr(10))
    except OSError:
        pass


def run_setup(mode: str, vam_root: str | Path, **kwargs: Any) -> int:
    """Entry of ``--setup-grok-bot``. Never raises; 0 = done, 1 = failed (the direct method stays)."""
    mode = str(mode or "").strip().lower()
    log_path = Path(vam_root) / "Saves" / "PluginData" / "AIBody" / "logs" / "grok_bot_setup.log"
    if mode == "cloud":
        lines, code = ["cloud: nothing installed; AIBody keeps the direct method (Grok's cloud through the xAI API)"], 0
    elif mode == "local":
        try:
            lines, code = install_local(vam_root, **kwargs), 0
        except Exception as e:  # noqa: BLE001 - the AIBody setup must never fail because of this optional step
            lines, code = [f"Grok Bot setup failed: {e}", "AIBody keeps the direct method (nothing changed)"], 1
    else:
        lines, code = [f"unknown --setup-grok-bot mode {mode!r} (local or cloud); nothing done"], 1
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            for line in lines:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
    except OSError:
        pass
    return code
