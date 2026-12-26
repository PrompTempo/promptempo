"""Where Promptempo keeps its own files, and where each AI tool keeps its data, on every OS."""
from __future__ import annotations

import os
import platform
import sys
import threading
from pathlib import Path

from .brand import NAME

SYSTEM = {"win32": "Windows", "darwin": "Darwin", "linux": "Linux"}.get(sys.platform, sys.platform)
try:
    HOME = Path.home()
except RuntimeError:
    raise SystemExit(f"can't tell where your home folder is. Set {'USERPROFILE' if SYSTEM == 'Windows' else 'HOME'} and try again") from None


def _env_path(var: str) -> Path | None:
    v = os.environ.get(var)
    return Path(v).expanduser() if v else None


def data_dir() -> Path:
    """Database, keys, caches. PROMPTEMPO_HOME overrides everything (handy for tests)."""
    if (p := _env_path("PROMPTEMPO_HOME")):
        return p
    if SYSTEM == "Windows":
        return (_env_path("LOCALAPPDATA") or HOME / "AppData" / "Local") / NAME
    if SYSTEM == "Darwin":
        return HOME / "Library" / "Application Support" / NAME
    return (_env_path("XDG_DATA_HOME") or HOME / ".local" / "share") / NAME


def config_dir() -> Path:
    if (p := _env_path("PROMPTEMPO_HOME")):
        return p
    if SYSTEM == "Windows":
        return (_env_path("APPDATA") or HOME / "AppData" / "Roaming") / NAME
    if SYSTEM == "Darwin":
        return HOME / "Library" / "Application Support" / NAME
    return (_env_path("XDG_CONFIG_HOME") or HOME / ".config") / NAME


def ensure_private_dir(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    if SYSTEM != "Windows":
        try:
            os.chmod(p, 0o700)
        except OSError:
            pass
    return p


def write_private(p: Path, data: str | bytes) -> None:
    """Replace a file in one step, readable by this user only. Half a file is never left behind."""
    ensure_private_dir(p.parent)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.unlink(missing_ok=True)
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def append_private(p: Path, line: str) -> None:
    """Add a line to a log that only this user can read."""
    ensure_private_dir(p.parent)
    with os.fdopen(os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "ab") as f:
        f.write(line.encode("utf-8") + b"\n")


def db_path() -> Path:
    return data_dir() / "promptempo.db"


def auth_log() -> Path:
    """What the optional Claude Code hook writes, see hooks/claude_session_start.py."""
    return data_dir() / "auth.jsonl"


def config_path() -> Path:
    return config_dir() / "config.json"


def default_device() -> str:
    """This computer's name, so you can tell several apart after putting their logs together. It can hold your own name. It's
    only in the database here and in files you make with `pt export`: a profile says how many computers and which kind you
    picked, and a company gets neither. `pt config set device.name anything` uses another and replaces this one."""
    return platform.node().split(".")[0] or "this-device"


# ---- tool data locations ----------------------------------------------------

def app_support(app: str) -> Path:
    """Per-user application data folder for desktop apps (VS Code family, etc.)."""
    if SYSTEM == "Windows":
        return (_env_path("APPDATA") or HOME / "AppData" / "Roaming") / app
    if SYSTEM == "Darwin":
        return HOME / "Library" / "Application Support" / app
    return (_env_path("XDG_CONFIG_HOME") or HOME / ".config") / app


def vscode_user_dir(app: str) -> Path:
    """User folder of a VS Code-based editor ('Code', 'Cursor', 'Windsurf', 'Antigravity', 'VSCodium')."""
    return app_support(app) / "User"


def claude_dir() -> Path:
    return _env_path("CLAUDE_CONFIG_DIR") or HOME / ".claude"


def siblings(base: str, needs: str) -> list[Path]:
    """Second settings folders next to the usual one, e.g. ~/.claude-work for a second account."""
    return sorted(p for sep in "-_" for p in HOME.glob(f"{base}{sep}*") if (p / needs).is_dir())


def codex_dir() -> Path:
    return _env_path("CODEX_HOME") or HOME / ".codex"


def dot_local(app: str) -> Path:
    """For tools that use ~/.local/share on Windows too: opencode and Kilo Code, through the xdg-basedir package."""
    return (_env_path("XDG_DATA_HOME") or HOME / ".local" / "share") / app


def xdg_data(app: str) -> Path:
    if SYSTEM == "Windows":
        return (_env_path("LOCALAPPDATA") or HOME / "AppData" / "Local") / app
    if SYSTEM == "Darwin":
        return HOME / ".local" / "share" / app      # opencode uses XDG paths on macOS too
    return (_env_path("XDG_DATA_HOME") or HOME / ".local" / "share") / app
