"""Factory Droid (experimental): ~/.factory/sessions/<cwd>/<id>.jsonl plus <id>.settings.json.

The .jsonl has the conversation (Anthropic-style blocks); the settings file has tokenUsage, a running
total for the session (since late 2026 also byModel) that is rewritten in place, with input excluding cache. New usage is dated by when
it was first seen. Subagent sessions have their own files, so a parent's child totals are ignored.
"""
from __future__ import annotations

import os
import re

from ... import paths
from ..base import Adapter, Root
from ..util import clean_project, dicts, first_line, iso_ts, matches, num, obj, read_small, sub, text_of, word


class Droid(Adapter):
    id, name, vendor = "droid", "Factory Droid", "Factory"
    experimental = True
    patterns = ("sessions/**/*.jsonl", "sessions/**/*.settings.json")

    def default_roots(self):
        return [Root(paths.HOME / ".factory")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            own: dict = {}          # your own models are logged as custom:<display name>-<number>
            for m in dicts((obj(read_small(root.path / "settings.json")) or {}).get("customModels")):
                own.setdefault(str(m.get("displayName") or m.get("model")).replace(" ", "-"), set()).add(word(m.get("model")))
            for f in matches(root.path, "sessions", "**", "*.jsonl"):
                c.read_lines(f, self.id, lambda b, sid: self.line(c, b, sid, root.device), os.path.basename(f)[:-6])
                c.flush()
            for f in matches(root.path, "sessions", "**", "*.settings.json"):
                with c.changed_file(f, self.id) as data:
                    d = obj(data)
                    u = sub(d, "tokenUsage")
                    if not u:
                        continue
                    sid, ts = os.path.basename(f)[:-len(".settings.json")], os.path.getmtime(f)
                    c.sess(self.id, sid, ts=ts, device=root.device)
                    model = str(sub(d, "effectiveFactoryRouterModel").get("modelId") or d.get("model") or "unknown-droid").removeprefix("custom:")
                    kinds = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheCreationTokens", "thinkingTokens")
                    counted = c.con.execute("SELECT 1 FROM usage WHERE tool=? AND sid=?", (self.id, sid)).fetchone()
                    if not sub(u, "byModel") or (counted and not self.saved(c, sid).get("split")):      # one total, or read as one before
                        c.cumulative(self.id, sid, ts, model, *(u.get(k) for k in kinds), device=root.device)
                        continue
                    c.sess(self.id, sid, meta={"split": True}, device=root.device)
                    total: dict = {}
                    for name in u["byModel"]:
                        n, name = sub(u, "byModel", name), name.removeprefix("custom:")
                        real = own.get(re.sub(r"-\d+$", "", name), ())
                        name = next(iter(real)) or name if len(real) == 1 else name         # two models can have the same display name
                        total[name] = [a + num(n.get(k)) for a, k in zip(total.get(name, [0] * 5), kinds)]
                    for name, n in total.items():
                        c.cumulative(self.id, sid, ts, name, *n, device=root.device, per_model=True)
            c.flush()

    def line(self, c, b, sid, dev):
        d = obj(b)
        if not d:
            return
        if d.get("type") == "session_start":
            cwd = d.get("cwd")
            c.sess(self.id, sid, project=clean_project(cwd), project_path=cwd, title=d.get("title"), rank=2, device=dev)
        elif d.get("type") == "message":
            m, ts = sub(d, "message"), iso_ts(d.get("timestamp"))
            content, key = m.get("content"), d.get("id") or f"{sid}:{ts}"
            c.sess(self.id, sid, ts=ts, device=dev)
            if m.get("role") == "user":
                text = text_of(content)
                if text.strip() and m.get("visibility") not in ("llm_only", "user_only") and not text.lstrip().startswith("<system-reminder>"):
                    c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                    c.msg(self.id, key, sid, ts, "user", len(text), device=dev)
            elif m.get("role") == "assistant":
                c.msg(self.id, key, sid, ts, "assistant", device=dev)
                for i, x in enumerate(dicts(content)):
                    if x.get("type") == "tool_use":
                        c.toolcall(self.id, x.get("id") or f"{key}:{i}", sid, ts, x.get("name"), device=dev)
