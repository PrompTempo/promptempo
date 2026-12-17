"""Adds the optional hook to Claude Code's settings.json, and takes it out again.

Only `pt setup` gets here. It shows the file and the command first and asks. Then one entry is added under
hooks.SessionStart; every other setting stays as it is. The file is copied to settings.json.promptempo-backup-TIME next
to it before it's changed, and replaced in one step, so it's never half written. A file that isn't valid JSON or isn't
laid out as expected is left alone. `pt setup --uninstall` removes that one entry. The copies stay until you delete them.

What the hook itself does is at the top of hooks/claude_session_start.py.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
import time
from pathlib import Path

from .. import paths

FILE = "promptempo/hooks/claude_session_start.py"
SCRIPT = Path(__file__).resolve().parent.parent.parent / FILE


def _settings() -> Path:
    return paths.claude_dir() / "settings.json"


def command() -> str:
    """Python, and the hook's file by its full path. Not `python -m`: that looks in the current folder first, which is
    whatever project was opened, so a project could bring its own code along.

    Claude Code hands this to a shell. On Windows that can be Git Bash, which drops backslashes, so it gets the slashes
    every shell there understands."""
    def quoted(path: str) -> str:
        if paths.SYSTEM != "Windows":
            return shlex.quote(path)
        path = path.replace("\\", "/")
        return path if re.fullmatch(r"[\w:/.-]+", path) else f'"{path}"'
    return f"{quoted(sys.executable)} {quoted(str(SCRIPT))}"


def _entry() -> dict:
    return {"type": "command", "command": command(), "timeout": 5}


def _laid_out(s) -> bool:
    hooks = s.get("hooks", {}) if isinstance(s, dict) else None
    groups = hooks.get("SessionStart", []) if isinstance(hooks, dict) else None
    return isinstance(groups, list) and all(
        isinstance(g, dict) and isinstance(g.get("hooks", []), list) and all(isinstance(h, dict) for h in g.get("hooks", [])) for g in groups)


def _read() -> dict:
    """Claude Code's settings. ValueError if they aren't something this can safely change."""
    p = _settings()
    try:
        s = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (ValueError, RecursionError):
        raise ValueError(f"{p} is not valid JSON, so it was left alone") from None
    if not _laid_out(s):
        raise ValueError(f"{p} isn't laid out the way Claude Code's settings are, so it was left alone")
    return s


def _groups(s: dict) -> list[dict]:
    return s.get("hooks", {}).get("SessionStart", [])


def _ours(h: dict) -> bool:
    return FILE in str(h.get("command", "")).replace("\\", "/")


def installed() -> bool:
    try:
        return any(_ours(h) for g in _groups(_read()) for h in g.get("hooks", []))
    except ValueError:
        return False


def up_to_date() -> bool:
    """It's there already, and just as it would be added now. ValueError if the settings can't be read."""
    return [h for g in _groups(_read()) for h in g.get("hooks", []) if _ours(h)] == [_entry()]


def install(dry_run: bool = False, uninstall: bool = False) -> list[str]:
    """What was done, or with dry_run what would be."""
    if uninstall and not installed():
        return []                   # nothing of ours in there: leave the file alone
    p, s = _settings(), _read()
    groups = []
    for g in _groups(s):
        rest = [h for h in g.get("hooks", []) if not _ours(h)]
        if len(rest) == len(g.get("hooks", [])):
            groups.append(g)
        elif rest:
            groups.append({**g, "hooks": rest})
    if not uninstall:
        groups.append({"hooks": [_entry()]})
    others = {k: v for k, v in s.get("hooks", {}).items() if k != "SessionStart"}
    s["hooks"] = {**others, "SessionStart": groups} if groups else others
    if not s["hooks"]:
        del s["hooks"]
    actions = [f"remove the promptempo SessionStart hook from {p}" if uninstall else f"add SessionStart hook to {p}: {command()}"]
    if dry_run:
        return actions
    if p.exists():
        backup = p.with_name(f"settings.json.promptempo-backup-{int(time.time())}")
        shutil.copy2(p, backup)
        actions.append(f"backed up the previous file to {backup}")
    _replace(p.resolve(), json.dumps(s, indent=2, ensure_ascii=False) + "\n")          # it can be a link into a dotfiles folder
    return actions


def _replace(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(".settings.json.promptempo.tmp")
    tmp.unlink(missing_ok=True)
    try:                            # the settings can hold keys, so nobody else may read the copy, not even for a moment
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            f.write(text)
        if p.exists():
            shutil.copymode(p, tmp)
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)
