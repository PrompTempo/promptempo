"""Adapter interface. One adapter per AI tool; each knows where that tool keeps its data on every OS."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from ..config import Config
from .util import matches, word


@dataclass
class Root:
    path: Path
    device: str | None = None       # None = this machine; set for copies synced from other machines
    label: str = "default"
    account: tuple[str, str | None] | None = None   # (fingerprint, account id) when the folder belongs to one account


@dataclass
class Detection:
    tool: str
    name: str
    found: bool
    roots: list[dict] = field(default_factory=list)   # [{path, exists, files, device}]
    note: str = ""
    experimental: bool = False
    token_data: bool = True


class Adapter:
    id = ""                 # stable id used in the database ('claude-code')
    name = ""               # display name ('Claude Code')
    vendor = ""
    token_data = True       # does the tool record token counts?
    experimental = False    # parser written from the format description, not yet checked on real data
    patterns: tuple[str, ...] = ()   # globs (relative to a root) that count as this tool's data, for detection

    def default_roots(self) -> list[Root]:
        return []

    current: Root | None = None      # the root being read, so the collector knows whose sessions these are

    def roots(self, cfg: Config):
        """Every folder to read, each once even if one links to another."""
        out = list(self.default_roots())
        for extra in (cfg.get("sources.extra_roots", {}) or {}).get(self.id, []) or []:
            out.append(Root(Path(os.path.expanduser(extra["path"])), extra.get("device"), extra.get("label", "extra"),
                            (f"cfg:{extra['account']}", None) if extra.get("account") else None))
        seen = set()
        for r in out:
            real = os.path.realpath(r.path)
            if real not in seen:
                seen.add(real)
                self.current = r
                yield r
        self.current = None

    def detect(self, cfg: Config) -> Detection:
        rows, found = [], False
        for r in self.roots(cfg):
            ok = r.path.exists()
            n = 0
            if ok:
                for pat in self.patterns or ("*",):
                    n += len(matches(r.path, pat))
            found = found or (ok and n > 0)
            rows.append({"path": str(r.path), "exists": ok, "files": n, "device": r.device, "label": r.label})
        return Detection(self.id, self.name, found, rows, experimental=self.experimental, token_data=self.token_data)

    def saved(self, c, sid: str) -> dict:
        """What earlier runs remembered about a session (its meta), for resuming in the middle of a log."""
        row = c.con.execute("SELECT meta FROM sessions WHERE tool=? AND sid=?", (self.id, word(sid))).fetchone()
        return json.loads(row[0]) if row and row[0] else {}

    def collect(self, c) -> None:     # c: collect.engine.Collector
        raise NotImplementedError
