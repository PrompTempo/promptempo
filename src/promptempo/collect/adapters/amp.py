"""Amp (experimental): ~/.local/share/amp/threads/T-*.json ($AMP_DATA_DIR).

One JSON file per thread: {id, title, created (ms), messages: [{role, messageId, content[], usage?}]},
and in some versions usageLedger.events[] describing the same calls. Input excludes cache, except that for
GPT models the uncached input is reported as cache creation. Recent versions may keep threads only on
Amp's servers, in which case there is nothing here to read.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, dicts, first_line, matches, num, obj, sub, text_of


class Amp(Adapter):
    id, name, vendor = "amp", "Amp", "Sourcegraph"
    experimental = True
    patterns = ("threads/T-*.json",)

    def default_roots(self):
        home = os.environ.get("AMP_DATA_DIR")
        return [Root(Path(home).expanduser() if home else paths.xdg_data("amp"))]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in matches(root.path, "threads", "T-*.json"):
                with c.changed_file(f, self.id) as data:
                    if d := obj(data):
                        self.thread(c, d, d.get("id") or os.path.basename(f)[:-5], root.device)
                c.flush()

    def thread(self, c, d, sid, dev):
        created = any_ts(d.get("created"))
        trees = sub(d, "env", "initial").get("trees")
        project = trees[0].get("displayName") if isinstance(trees, list) and trees and isinstance(trees[0], dict) else None
        c.sess(self.id, sid, ts=created, project=project, title=d.get("title"), rank=3, latest=True, device=dev)
        ledger = {str(e.get("toMessageId") or e.get("id")): e for e in dicts(sub(d, "usageLedger").get("events"))}
        at = created
        for i, m in enumerate(dicts(d.get("messages"))):
            mid, u, content = m.get("messageId", i), sub(m, "usage"), m.get("content")
            led = ledger.pop(str(mid), {})
            at = any_ts(u.get("timestamp") or led.get("timestamp") or sub(m, "meta").get("sentAt")) or at
            key = f"{sid}:{mid}"
            c.sess(self.id, sid, ts=at, device=dev)
            if m.get("role") == "user":
                text = text_of(content)
                if text.strip():
                    c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                    c.msg(self.id, key, sid, at, "user", len(text), device=dev)
            elif m.get("role") == "assistant":
                c.msg(self.id, key, sid, at, "assistant", device=dev)
                for j, b in enumerate(dicts(content)):
                    if b.get("type") == "tool_use":
                        c.toolcall(self.id, b.get("id") or f"{key}:{j}", sid, at, b.get("name"), device=dev)
                if u:
                    self.spend(c, key, sid, at, u.get("model"), u.get("inputTokens"), u.get("outputTokens"), u, dev)
                elif led:
                    self.ledger(c, key, sid, at, led, dev)
        for k, e in ledger.items():
            self.ledger(c, f"{sid}:{k}", sid, any_ts(e.get("timestamp")) or created, e, dev)

    def ledger(self, c, key, sid, ts, e, dev):
        t = sub(e, "tokens")
        self.spend(c, key, sid, ts, e.get("model"), t.get("input"), t.get("output"), t, dev)

    def spend(self, c, key, sid, ts, model, inp, out, cache, dev):
        inp, cw = num(inp), num(cache.get("cacheCreationInputTokens"))
        if str(model).startswith("gpt-") and not inp:
            inp, cw = cw, 0
        c.usage(self.id, key, sid, ts, model or "unknown-amp", inp, out, cache.get("cacheReadInputTokens"), cw, device=dev)
