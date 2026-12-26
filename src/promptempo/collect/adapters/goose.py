"""Goose (experimental): sessions/sessions.db in Goose's data folder ($GOOSE_PATH_ROOT/data).

usage_ledger has one row per model call with input including cache. Databases without it only have
running totals per session (accumulated_*_tokens). Message times are seconds, session times UTC text.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, num, obj, parsed, sub


class Goose(Adapter):
    id, name, vendor = "goose", "Goose", "Block"
    experimental = True
    patterns = ("sessions/sessions.db",)

    def default_roots(self):
        if os.environ.get("GOOSE_PATH_ROOT"):
            return [Root(Path(os.environ["GOOSE_PATH_ROOT"]).expanduser() / "data")]
        if paths.SYSTEM == "Windows":
            return [Root(paths.app_support("Block") / "goose" / "data")]
        mac = [Root(paths.app_support("goose"))] if paths.SYSTEM == "Darwin" else []
        return [Root(paths.xdg_data("goose"))] + mac

    def collect(self, c):
        for root in self.roots(c.cfg):
            f = root.path / "sessions" / "sessions.db"
            if f.exists():
                with c.changed_db(f, self.id) as (con, since):
                    if con:
                        self.database(c, con, since, root.device)
                c.flush()

    def database(self, c, con, since, dev):
        cols = {t: {r[1] for r in con.execute(f"PRAGMA table_info({t})")} for t in ("sessions", "usage_ledger", "messages")}
        pick = lambda t, names: ", ".join(n if n in cols[t] else f"NULL AS {n}" for n in names)
        if cols["messages"]:
            agents = {sid for sid, kind in con.execute(f"SELECT id, {pick('sessions', ['session_type'])} FROM sessions") if kind == "sub_agent"}
            names = ["id", "session_id", "role", "content_json", "created_timestamp", "metadata_json"]
            for mid, sid, role, content, ts, about in con.execute(f"SELECT {pick('messages', names)} FROM messages WHERE created_timestamp>=?", (since,)):
                typed = sid not in agents and (obj(about) or {}).get("userVisible") is not False     # Goose adds the time, compaction requests, ...
                if typed or role != "user":
                    self.message(c, f"{sid}:{mid}", sid, role, content, any_ts(ts), dev)
        if cols["usage_ledger"]:
            names = ["id", "session_id", "created_timestamp", "model", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost", "cost_source"]
            for rid, sid, ts, model, inp, out, cr, cw, cost, how in con.execute(
                    f"SELECT {pick('usage_ledger', names)} FROM usage_ledger WHERE created_timestamp>=?", (since,)):
                if how != "carried_forward":
                    c.usage(self.id, f"{sid}:{rid}", sid, any_ts(ts), model, max(0, num(inp) - num(cr) - num(cw)), out, cr, cw,
                            ext_cost=cost, device=dev)
        names = ["id", "name", "description", "working_dir", "created_at", "updated_at", "model_config_json", "accumulated_input_tokens",
                 "accumulated_output_tokens", "accumulated_cache_read_tokens", "accumulated_cache_write_tokens", "accumulated_cost"]
        for sid, name, desc, cwd, a, b, conf, inp, out, cr, cw, cost in con.execute(f"SELECT {pick('sessions', names)} FROM sessions"):
            if (any_ts(b) or since) < since:
                continue
            c.sess(self.id, sid, ts=any_ts(a), project=clean_project(cwd), project_path=cwd, title=name or desc, rank=2, latest=True, device=dev)
            c.sess(self.id, sid, ts=any_ts(b), device=dev)
            if inp or out:          # whatever the ledger doesn't cover
                c.cumulative(self.id, sid, any_ts(b), (obj(conf) or {}).get("model_name") or "unknown-goose",
                             max(0, num(inp) - num(cr) - num(cw)), out, cr, cw, ext_cost=cost, device=dev)

    def message(self, c, key, sid, role, content, ts, dev):
        items = dicts(parsed(content))
        if role == "user":
            text = "\n".join(t for x in items if x.get("type") == "text" and not (t := str(x.get("text") or "")).lstrip().startswith("<turn-context>"))
            if text.strip():                    # a user message with only tool results isn't a prompt
                c.sess(self.id, sid, ts=ts, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, key, sid, ts, "user", len(text), device=dev)
        elif role == "assistant":
            c.msg(self.id, key, sid, ts, "assistant", device=dev)
            for i, x in enumerate(items):
                if x.get("type") == "toolRequest":
                    c.toolcall(self.id, f"{key}:{x.get('id') or i}", sid, ts, sub(x, "toolCall", "value").get("name"), device=dev)
