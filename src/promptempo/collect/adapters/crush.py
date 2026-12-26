"""Crush (experimental): one .crush/crush.db per project, listed in projects.json in Crush's data folder.

Crush keeps no usable token totals (its counters hold the size of the last call), only a running dollar
cost per session. So this adapter reports cost, prompts, replies and tool calls. Times are seconds.
Only projects inside the home folder are opened.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, in_home, obj, parsed, read_small, sub


class Crush(Adapter):
    id, name, vendor = "crush", "Crush", "Charm"
    experimental = True
    token_data = False
    patterns = ("projects.json", "crush.db")

    def default_roots(self):
        home = os.environ.get("CRUSH_GLOBAL_DATA")
        return [Root(Path(home).expanduser() if home else paths.xdg_data("crush"))]

    def databases(self, root):
        yield root.path / "crush.db", None
        for p in dicts((obj(read_small(root.path / "projects.json")) or {}).get("projects")):
            if isinstance(p.get("path"), str) and isinstance(p.get("data_dir") or "", str):
                d = Path(p["path"]) / (p.get("data_dir") or ".crush")       # an absolute data_dir wins
                if in_home(d):
                    yield d / "crush.db", p["path"]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f, cwd in self.databases(root):
                if f.exists():
                    with c.changed_db(f, self.id) as (con, since):
                        if con:
                            self.database(c, con, since, cwd, root.device)
                    c.flush()

    def database(self, c, con, since, cwd, dev):
        agents = {sid for (sid,) in con.execute("SELECT id FROM sessions WHERE parent_session_id IS NOT NULL")}
        for sid, parent, title, cost, a, b in con.execute(
                "SELECT id, parent_session_id, title, cost, created_at, updated_at FROM sessions WHERE updated_at>=?", (since,)):
            c.sess(self.id, sid, ts=any_ts(a), project=clean_project(cwd), project_path=cwd, title=title, rank=2, latest=True, device=dev)
            c.sess(self.id, sid, ts=any_ts(b), device=dev)
            if cost and not parent:             # a subagent's cost is added to its parent
                c.cumulative(self.id, sid, any_ts(b), "unknown-crush", ext_cost=cost, device=dev)
        for mid, sid, role, parts, ts in con.execute("SELECT id, session_id, role, parts, created_at FROM messages WHERE created_at>=?", (since,)):
            items, ts = dicts(parsed(parts)), any_ts(ts)
            if role == "user" and sid not in agents:        # a subagent's prompt was written by the main agent
                text = "\n".join(str(sub(x, "data").get("text") or "") for x in items if x.get("type") == "text")
                c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, mid, sid, ts, "user", len(text), device=dev)
            elif role == "assistant":
                c.msg(self.id, mid, sid, ts, "assistant", device=dev)
                for i, x in enumerate(items):
                    if x.get("type") == "tool_call":
                        c.toolcall(self.id, sub(x, "data").get("id") or f"{mid}:{i}", sid, ts, sub(x, "data").get("name"), device=dev)
