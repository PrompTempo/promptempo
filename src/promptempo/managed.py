"""Settings a company's IT team can fix on a work computer.

A JSON file in a folder only administrators can write to:
  Linux    /etc/promptempo/managed.json
  macOS    /Library/Application Support/promptempo/managed.json
  Windows  %ProgramData%\\promptempo\\managed.json

{
  "company": "Acme",
  "settings": {"privacy.store_titles": false, "privacy.keep_names_days": 30, "account.server": "https://..."},
  "block": ["publish", "cards", "login", "company", "prices", "updates"]
}

Values under "settings" win over the person's own and can't be changed from the app. "block" turns
features off. This is for honest configuration, not for control: the app is open source and runs as the
person using it, so it can't stop somebody who sets out to get around it.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import paths

FEATURES = {"publish": "publishing to a leaderboard", "cards": "making cards, posters and badges to share", "login": "signing in to a Promptempo site",
            "company": "sending usage to a company workspace", "prices": "fetching price lists", "updates": "checking for updates"}


def location() -> Path:
    if os.environ.get("PROMPTEMPO_HOME"):            # tests and portable installs keep everything in one folder
        return Path(os.environ["PROMPTEMPO_HOME"]) / "managed.json"
    if paths.SYSTEM == "Windows":
        return Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "promptempo" / "managed.json"
    if paths.SYSTEM == "Darwin":
        return Path("/Library/Application Support/promptempo/managed.json")
    return Path("/etc/promptempo/managed.json")


def load() -> dict:
    """{} without a file. A file that can't be read stops the app: falling back to the person's own
    settings could share something the company meant to keep in."""
    p = location()
    try:
        raw = p.read_text(encoding="utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except OSError as e:
        raise SystemExit(f"can't read your company's settings at {p}: {e.strerror}")
    try:
        d = json.loads(raw)
        ok = isinstance(d, dict) and isinstance(d.get("settings", {}), dict) and isinstance(d.get("block", []), list) and set(d.get("block", [])) <= set(FEATURES)
    except (ValueError, TypeError, RecursionError):
        ok = False
    if not ok:
        raise SystemExit(f"your company's settings at {p} aren't valid, so Promptempo won't start. Ask whoever manages this computer")
    return d
