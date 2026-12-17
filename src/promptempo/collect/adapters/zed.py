"""Zed's agent (experimental): threads/threads.db in Zed's data folder, one zstd-compressed JSON per thread.

cumulative_token_usage is a running total (input excludes cache), so what's new since the last run is
dated by the thread's last update. Messages carry no times; they get the time the thread was first seen.
Claude Code, Codex and Gemini running inside Zed write their own logs and aren't here.
"""
from __future__ import annotations

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, obj, sub, unzstd


class Zed(Adapter):
    id, name, vendor = "zed", "Zed", "Zed Industries"
    experimental = True
    patterns = ("threads/threads.db",)

    def default_roots(self):
        if paths.SYSTEM == "Darwin":
            return [Root(paths.app_support("Zed"))]
        return [Root(paths.xdg_data("Zed" if paths.SYSTEM == "Windows" else "zed"))]

    def collect(self, c):
        for root in self.roots(c.cfg):
            f = root.path / "threads" / "threads.db"
            if not f.exists():
                continue
            with c.changed_db(f, self.id) as (con, since):
                if con:
                    cols = {r[1] for r in con.execute("PRAGMA table_info(threads)")}
                    folder = "folder_paths" if "folder_paths" in cols else "NULL"
                    for sid, title, at, kind, data, cwd in con.execute(f"SELECT id, summary, updated_at, data_type, data, {folder} FROM threads"):
                        ts = any_ts(at)
                        if ts and ts < since:
                            continue
                        try:
                            raw = unzstd(data) if kind == "zstd" else data
                        except ValueError as e:
                            c.note(self.id, f, e)
                            continue
                        if raw is None:
                            c.log.append("zed: threads were skipped: pip install zstandard")
                            break
                        self.thread(c, str(sid), title, ts, obj(raw) or {}, (cwd or "").split("\n")[0] or None, root.device)
            c.flush()

    def thread(self, c, sid, title, ts, d, cwd, dev):
        if d.get("imported"):
            return
        row = c.con.execute("SELECT first_ts FROM sessions WHERE tool=? AND sid=?", (self.id, sid)).fetchone()
        first = row[0] if row and row[0] else ts
        c.sess(self.id, sid, ts=ts, project=clean_project(cwd), project_path=cwd, title=title or d.get("title"), rank=3, latest=True, device=dev)
        for i, m in enumerate(dicts(d.get("messages"))):
            user, agent = sub(m, "User"), sub(m, "Agent")
            if user:
                text = "\n".join(b["Text"] for b in dicts(user.get("content")) if isinstance(b.get("Text"), str))
                c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, f"{sid}:{user.get('id') or i}", sid, first, "user", len(text), device=dev)
            elif agent:
                c.msg(self.id, f"{sid}:{i}", sid, first, "assistant", device=dev)
                for j, b in enumerate(dicts(agent.get("content"))):
                    if sub(b, "ToolUse"):
                        c.toolcall(self.id, f"{sid}:{sub(b, 'ToolUse').get('id') or f'{i}:{j}'}", sid, first, sub(b, "ToolUse").get("name"), device=dev)
        u = sub(d, "cumulative_token_usage")
        if u:
            c.cumulative(self.id, sid, ts, sub(d, "model").get("model") or "unknown-zed", u.get("input_tokens"), u.get("output_tokens"),
                         u.get("cache_read_input_tokens"), u.get("cache_creation_input_tokens"), device=dev)
