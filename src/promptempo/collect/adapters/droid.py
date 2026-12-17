"""Factory Droid (experimental): ~/.factory/sessions/<cwd>/<id>.jsonl plus <id>.settings.json.

The .jsonl has the conversation (Anthropic-style blocks); the settings file has tokenUsage, a running
total for the session that is rewritten in place, with input excluding cache. New usage is dated by when
it was first seen. Subagent sessions have their own files, so a parent's child totals are ignored.
"""
from __future__ import annotations

import os

from ... import paths
from ..base import Adapter, Root
from ..util import clean_project, dicts, first_line, iso_ts, matches, obj, sub, text_of


class Droid(Adapter):
    id, name, vendor = "droid", "Factory Droid", "Factory"
    experimental = True
    patterns = ("sessions/**/*.jsonl", "sessions/**/*.settings.json")

    def default_roots(self):
        return [Root(paths.HOME / ".factory")]

    def collect(self, c):
        for root in self.roots(c.cfg):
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
                    model = sub(d, "effectiveFactoryRouterModel").get("modelId") or d.get("model") or "unknown-droid"
                    c.cumulative(self.id, sid, ts, str(model).removeprefix("custom:"), u.get("inputTokens"), u.get("outputTokens"),
                                 u.get("cacheReadTokens"), u.get("cacheCreationTokens"), u.get("thinkingTokens"), device=root.device)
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
