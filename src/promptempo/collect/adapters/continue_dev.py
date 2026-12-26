"""Continue (experimental): ~/.continue ($CONTINUE_GLOBAL_DIR).

dev_data/devdata.sqlite, table tokens_generated, has one row per model call: Continue's own estimate of
prompt and generated tokens, with no session, cache or cost. sessions/<id>.json has the conversations,
without per-message times, so everything in one is dated by when it was created. The CLI (cn) writes no dev_data, but
keeps each reply's real usage in its session; prompt_tokens there leaves the cache out.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, bare_model, clean_project, dicts, first_line, matches, obj, parsed, read_small, sub, text_of


class Continue(Adapter):
    id, name, vendor = "continue", "Continue", "Continue"
    experimental = True
    patterns = ("dev_data/devdata.sqlite", "sessions/*.json")

    def default_roots(self):
        home = os.environ.get("CONTINUE_GLOBAL_DIR")
        return [Root(Path(home).expanduser() if home else paths.HOME / ".continue")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            f = root.path / "dev_data" / "devdata.sqlite"
            if f.exists():
                with c.changed_db(f, self.id) as (con, _):
                    for rid, model, out, inp, at in con.execute("SELECT id, model, tokens_generated, tokens_prompt, timestamp FROM tokens_generated") if con else ():
                        c.usage(self.id, f"dev:{root.device}:{rid}:{at}", f"calls-{str(at)[:10]}", any_ts(at), bare_model(model), inp, out, device=root.device)
            index = {str(s.get("sessionId")): any_ts(s.get("dateCreated")) for s in dicts(parsed(read_small(root.path / "sessions" / "sessions.json")))}
            for f in matches(root.path, "sessions", "*.json"):
                if os.path.basename(f) != "sessions.json":
                    with c.changed_file(f, self.id) as data:
                        if d := obj(data):
                            self.session(c, d, str(d.get("sessionId") or os.path.basename(f)[:-5]), index, root.device)
            c.flush()

    def session(self, c, d, sid, index, dev):
        ts, cwd = index.get(sid), d.get("workspaceDirectory")
        c.sess(self.id, sid, ts=ts, project=clean_project(cwd), project_path=cwd, title=d.get("title"), rank=3, latest=True, device=dev)
        for i, h in enumerate(dicts(d.get("history"))):
            m = sub(h, "message")
            if m.get("role") == "user":
                text = text_of(m.get("content"))
                c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, f"{sid}:{i}", sid, ts, "user", len(text), device=dev)
            elif m.get("role") == "assistant":
                c.msg(self.id, f"{sid}:{i}", sid, ts, "assistant", device=dev)
                if u := sub(m, "usage"):
                    cache = sub(u, "prompt_tokens_details")
                    c.usage(self.id, f"{sid}:{i}", sid, ts, bare_model(u.get("model")), u.get("prompt_tokens"), u.get("completion_tokens"),
                            cache.get("cache_read_tokens"), cache.get("cache_write_tokens"), device=dev)
                for j, t in enumerate(dicts(m.get("toolCalls"))):
                    c.toolcall(self.id, t.get("id") or f"{sid}:{i}:{j}", sid, ts, sub(t, "function").get("name"), device=dev)
