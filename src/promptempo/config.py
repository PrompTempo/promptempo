"""User configuration: privacy, sources, pricing endpoints, sharing, account and company sync.

Stored as JSON (config.json in the platform config folder). Missing keys fall back to DEFAULTS,
so old config files keep working as new settings are added.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from . import managed, paths

LITELLM_PRICES = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"

DEFAULTS: dict[str, Any] = {
    "device": {
        "name": None,                      # label for this machine; defaults to the hostname
    },
    "privacy": {
        # What the local database keeps. Turning one off also scrubs what is already stored.
        "store_titles": True,              # chat / session titles
        "store_projects": True,            # project folder names (off: replaced by a stable hash)
        "store_project_paths": True,       # full working-directory paths ("locations")
        "store_prompt_lengths": True,      # character counts of your prompts (never the text)
        "store_tool_names": True,          # names of tools the agents called (Bash, Edit, ...)
        "store_auth_fingerprints": True,   # which credential a session used, as a one-way hash
        "keep_names_days": None,           # forget titles, project names and paths of sessions older than this
        "offline": True,                   # how it starts: no network at all until `pt online`
    },
    "sources": {
        "disabled": [],                    # adapter ids to skip, e.g. ["cursor"]
        "extra_roots": {},                 # {"codex": [{"path": "~/laptop-copy/.codex", "device": "laptop", "account": "work"}]}
        "estimate_deleted": False,         # estimate what Claude Code cost before the oldest log it still has; never shared
    },
    "pricing": {
        # Price lists fetched over HTTPS and merged in order: bundled < endpoints < overrides.
        "endpoints": [
            {"name": "litellm", "url": LITELLM_PRICES, "format": "litellm", "enabled": True},
        ],
        "refresh_hours": 24,
        "overrides": {},                   # {"model-id": {"input": 3, "output": 15, "cache_read": 0.3}}
        "aliases": {},                     # {"internal-name": "public-model-id"}
    },
    "share": {
        "handle": None,                    # public name on cards and posters
        "endpoint": None,                  # leaderboard server for `pt publish`
        "crew": None,                      # optional group to be ranked with: a team, school or friend group
        "auto_publish": False,             # refresh your published profile once a day when the schedule runs
        "published": None,                 # filled in by `pt publish`
        "agreed": None,                    # what the last publish contained; daily refreshes never add to it
        "real_name_ok": [],                # public names you confirmed although they match your real one
        "include": {"tools": True, "models": True, 
                    "cost": True, "hours": True, "months": True,       # published profiles: cost, hour-of-week
                    "calendar": False},                # pattern, totals per month, and how active each single day was
    },
    "accounts": {},                        # {"acct:0123456789ab": {"name": "Work", "share": false, "sync": true,
                                           #   "plan_usd_month": 100, "same_as": "other id"}}; see `pt accounts`.
                                           # sync: only accounts with true are ever sent to a company
    "insights": {
        "plan_usd_month": None,            # what you pay for AI subscriptions, to show API value per dollar
    },
    "account": {
        "mode": "local",                   # local | cloud
        "server": None,                    # cloud / company server base URL
        "since": None,                     # filled in by `pt login`
        "org": None,                       # filled in by `pt org join`
    },
    "sync": {
        "enabled": False,                  # send to your company on a schedule: `pt sync --auto on`
        "last": None,                      # when something was last sent
        "cursor": None,                    # what has been sent already
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _put(tree: dict, dotted: str, value: Any) -> None:
    *parts, last = dotted.split(".")
    for p in parts:
        if not isinstance(tree.get(p), dict):
            tree[p] = {}
        tree = tree[p]
    tree[last] = value


class Blocked(ValueError):
    """A setting or feature is turned off, by the person or by their company."""


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or paths.config_path()
        self.user = self._read()
        self.managed = managed.load()
        self.changed: dict[str, Any] = {}       # what this object was told to change, and hasn't saved
        self._refresh()

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            user = json.loads(self.path.read_text(encoding="utf-8"))
        except (ValueError, RecursionError) as e:
            raise SystemExit(f"config file is not valid JSON: {self.path} ({e})")
        if not isinstance(user, dict):
            raise SystemExit(f"config file doesn't hold settings: {self.path}")
        return user

    def _refresh(self) -> None:
        """Defaults, then the person's settings, then what their company has fixed."""
        self.data = _merge(DEFAULTS, self.user)
        for dotted, value in (self.managed.get("settings") or {}).items():
            _put(self.data, dotted, copy.deepcopy(value))

    def locked(self, dotted: str) -> bool:
        return dotted in (self.managed.get("settings") or {})

    def allow(self, feature: str) -> None:
        """Raise Blocked if this can't be used here. Everything that goes online asks first."""
        if self.get("privacy.offline") and feature != "cards":
            raise Blocked("Promptempo is offline, so nothing goes in or out. To allow it: pt online")
        if feature in self.managed.get("block", []):
            raise Blocked(f"{self.managed.get('company') or 'your company'} turned off {managed.FEATURES[feature]} on this computer")

    def get(self, dotted: str, default: Any = None) -> Any:
        cur: Any = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def set(self, dotted: str, value: Any) -> None:
        """Set a value in the user layer (only what differs from defaults is written)."""
        if self.locked(dotted):
            if value != self.get(dotted):
                raise Blocked(f"{dotted} is set by {self.managed.get('company') or 'your company'} on this computer")
            return
        _put(self.user, dotted, value)
        self.changed[dotted] = value
        self._refresh()

    def save(self) -> None:
        """Write down what was changed here, and nothing else. The dashboard can be open for days, and mustn't undo a
        `pt offline` typed in a terminal in the meantime."""
        self.user = self._read()
        for dotted, value in self.changed.items():
            _put(self.user, dotted, value)
        self.changed = {}
        self._refresh()
        paths.write_private(self.path, json.dumps(self.user, indent=2) + "\n")

    @property
    def device(self) -> str:
        return self.get("device.name") or paths.default_device()

    def privacy(self, key: str) -> bool:
        return bool(self.get(f"privacy.{key}", True))


def parse_value(text: str) -> Any:
    """CLI values: JSON if it parses (true, 3, ["a"]), else the raw string."""
    try:
        return json.loads(text)
    except ValueError:
        return text
