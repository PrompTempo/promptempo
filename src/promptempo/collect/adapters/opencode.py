"""opencode (experimental): <data>/opencode (default ~/.local/share/opencode), in three generations.

  storage/session|message|part/**.json    one file per record (before 1.2)
  opencode.db: message, part, session     1.2 to 1.17; `data` is the same JSON as the files
  opencode.db: session_message, ...       2.x; user / assistant rows, tools in content[] or session_part
Message ids survive each migration, so a record seen in two places counts once. All five token buckets
(input, output, reasoning, cache read, cache write) are separate. Times are milliseconds.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, matches, num, obj, sub


class OpenCode(Adapter):
    id, name, vendor = "opencode", "opencode", "SST"
    experimental = True
    patterns = ("storage/message/*/*.json", "opencode*.db")

    def default_roots(self):
        return [Root(paths.dot_local("opencode"))]

    def collect(self, c):
        for root in self.roots(c.cfg):
            self.files(c, root)
            dbs = set(matches(root.path, "opencode*.db"))
            if os.environ.get("OPENCODE_DB") and root.label == "default":
                dbs.add(str(root.path / Path(os.environ["OPENCODE_DB"]).expanduser()))      # absolute wins over the root
            for f in sorted(dbs):
                if os.path.exists(f):
                    self.database(c, f, root.device)
            c.flush()

    # ---- shared ---------------------------------------------------------------------

    def session(self, c, sid, directory, title, created, updated, dev):
        c.sess(self.id, sid, ts=any_ts(created), project=clean_project(directory), project_path=directory, title=title, rank=3, latest=True, device=dev)
        c.sess(self.id, sid, ts=any_ts(updated), device=dev)

    def spend(self, c, mid, sid, ts, model, provider, d, dev):
        tok = sub(d, "tokens")
        if not tok or provider == "claude-agent":       # claude-agent runs Claude Code, which keeps its own log
            return
        n, cache = (lambda k: num(tok.get(k))), sub(tok, "cache")
        if any((n("input"), n("output"), n("reasoning"), cache.get("read"), cache.get("write"))):
            c.usage(self.id, mid, sid, ts, model or "unknown-opencode", n("input"), n("output") + n("reasoning"), cache.get("read"),
                    cache.get("write"), 0, reasoning=n("reasoning"), device=dev, ext_cost=d.get("cost"))

    def message(self, c, mid, sid, d, ts, dev):
        c.sess(self.id, sid, ts=ts, device=dev)
        if d.get("role") == "user":
            c.msg(self.id, mid, sid, ts, "user", device=dev)
        elif d.get("role") == "assistant":
            c.msg(self.id, mid, sid, ts, "assistant", device=dev)
            self.spend(c, mid, sid, ts, d.get("modelID"), d.get("providerID"), d, dev)

    # ---- JSON files -------------------------------------------------------------------

    def files(self, c, root):
        dev = root.device
        for kind in ("session", "message", "part"):
            for f in matches(root.path, "storage", kind, "*", "*.json"):
                with c.changed_file(f, self.id) as data:
                    d, folder = obj(data) or {}, f.split(os.sep)[-2]
                    if kind == "session" and d.get("id"):
                        t = sub(d, "time")
                        self.session(c, d["id"], d.get("directory"), d.get("title"), t.get("created"), t.get("updated"), dev)
                    elif kind == "message" and d:
                        self.message(c, d.get("id") or os.path.basename(f)[:-5], d.get("sessionID") or folder, d, any_ts(sub(d, "time").get("created")), dev)
                    elif kind == "part" and d.get("type") == "tool":
                        c.toolcall(self.id, d.get("callID") or d.get("id") or f, d.get("sessionID") or d.get("messageID") or folder,
                                   any_ts(sub(d, "state", "time").get("start")), d.get("tool"), device=dev)

    # ---- SQLite -------------------------------------------------------------------------

    def database(self, c, f, dev):
        with c.changed_db(f, self.id) as (con, since):
            if not con:
                return
            ms = int(since * 1000)
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            forks = set()
            for t in ("session", "session_v2"):
                if t in tables:
                    cols = {r[1] for r in con.execute(f"PRAGMA table_info({t})")}
                    fork = "fork_session_id" if "fork_session_id" in cols else "NULL"
                    for sid, directory, title, a, b, fk in con.execute(
                            f"SELECT id, directory, title, time_created, time_updated, {fork} FROM {t} WHERE time_updated>=?", (ms,)):
                        self.session(c, sid, directory, title, a, b, dev)
                        if fk:
                            forks.add(sid)
            # a fork starts with copies of the original's messages under new ids: they're older than the fork itself
            began = dict(con.execute("SELECT id, time_created FROM session")) if "session" in tables else {}
            skip = set()
            if "message" in tables:
                skip = self.not_typed(con, tables, ms)
                for mid, sid, created, data in con.execute("SELECT id, session_id, time_created, data FROM message WHERE time_updated>=?", (ms,)):
                    d = obj(data)
                    if num(sub(d, "time").get("created") or created) < num(began.get(sid)) - 1000:
                        skip.add(mid)
                    elif d and mid not in skip:
                        self.message(c, mid, sid, d, any_ts(sub(d, "time").get("created") or created), dev)
            if "part" in tables:
                for pid, sid, created, data, role in con.execute(
                        "SELECT p.id, p.session_id, p.time_created, p.data, json_extract(m.data, '$.role') FROM part p JOIN message m "
                        "ON m.id=p.message_id WHERE p.time_updated>=? AND json_extract(p.data, '$.type') IN ('tool', 'text')", (ms,)):
                    d = obj(data) or {}
                    if d.get("type") == "tool":
                        c.toolcall(self.id, d.get("callID") or pid, sid, any_ts(created), d.get("tool"), device=dev)
                    elif role == "user" and not d.get("synthetic") and d.get("text"):
                        mid = con.execute("SELECT message_id FROM part WHERE id=?", (pid,)).fetchone()[0]
                        if mid not in skip:
                            c.msg(self.id, mid, sid, any_ts(created), "user", len(str(d["text"])), device=dev)
            if "session_message" in tables:
                self.v2(c, con, ms, forks, dev)
            if "session_part" in tables:
                for mid, sid, call, data, i in con.execute("SELECT message_id, session_id, call_id, data, ordinal FROM session_part WHERE type='tool'"):
                    row = con.execute("SELECT time_created FROM session_message WHERE id=?", (mid,)).fetchone()
                    if row and row[0] >= ms - 86_400_000:
                        c.toolcall(self.id, call or f"{mid}:{i}", sid, any_ts(row[0]), (obj(data) or {}).get("name"), device=dev)

    @staticmethod
    def not_typed(con, tables, ms) -> set:
        """'user' messages nobody typed: a compaction, the "continue" after it, and what an agent asks a subagent."""
        asked = {mid: sid for mid, sid, data in con.execute("SELECT id, session_id, data FROM message WHERE time_updated>=?", (ms,))
                 if (obj(data) or {}).get("role") == "user"}
        out, kinds = set(), {}
        if "part" in tables:
            for mid in asked:
                for (data,) in con.execute("SELECT data FROM part WHERE message_id=?", (mid,)):
                    d = obj(data) or {}
                    kinds.setdefault(mid, set()).add("compaction" if d.get("synthetic") else d.get("type"))
            out = {mid for mid, k in kinds.items() if k == {"compaction"}}
        if "session" in tables and "parent_id" in {r[1] for r in con.execute("PRAGMA table_info(session)")}:
            agents = {sid for (sid,) in con.execute("SELECT id FROM session WHERE parent_id IS NOT NULL")}
            out |= {mid for mid, sid in asked.items() if sid in agents}
        return out

    def v2(self, c, con, ms, forks, dev):
        # rows have no update time, so look a day further back for replies that were still streaming
        rows = con.execute("SELECT id, session_id, type, time_created, data FROM session_message WHERE time_created>=? "
                           "ORDER BY time_created", (ms - 86_400_000,)).fetchall()
        seen = set()
        for mid, sid, typ, created, data in sorted(rows, key=lambda r: r[1] in forks):
            d, ts = obj(data) or {}, any_ts(created)
            model, tok = sub(d, "model"), sub(d, "tokens")
            same = (typ, created, str(model.get("id")), str(tok), str(d.get("text")))
            if sid in forks and same in seen:
                continue            # a fork starts with copies of the original's messages under new ids
            seen.add(same)
            c.sess(self.id, sid, ts=ts, device=dev)
            if typ == "user":
                text = str(d.get("text") or "")
                c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, mid, sid, ts, "user", len(text), device=dev)
            elif typ == "assistant":
                c.msg(self.id, mid, sid, ts, "assistant", device=dev)
                for i, b in enumerate(dicts(d.get("content"))):
                    if b.get("type") == "tool":
                        c.toolcall(self.id, b.get("id") or f"{mid}:{i}", sid, ts, b.get("name"), device=dev)
            if typ in ("assistant", "compaction"):
                self.spend(c, mid, sid, ts, model.get("id"), model.get("providerID"), d, dev)
