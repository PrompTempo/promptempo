"""Qwen Code (experimental): ~/.qwen/projects/<cwd>/chats/<session>.jsonl ($QWEN_RUNTIME_DIR, $QWEN_HOME).

Lines are {uuid, sessionId, timestamp, type, subtype?, cwd, model?, message: {parts[]}, usageMetadata?}.
The prompt count includes cached tokens. Thinking is inside the output count unless the total only adds
up with it counted separately.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ...db import h64
from ..base import Adapter, Root
from ..util import clean_project, dicts, first_line, iso_ts, matches, num, obj, sub, text_of


class Qwen(Adapter):
    id, name, vendor = "qwen-code", "Qwen Code", "Alibaba"
    experimental = True
    patterns = ("projects/*/chats/**/*.jsonl", "projects/*/subagents/*/*.jsonl")

    def default_roots(self):
        home = os.environ.get("QWEN_RUNTIME_DIR") or os.environ.get("QWEN_HOME")
        return [Root(Path(home).expanduser() if home else paths.HOME / ".qwen")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for pat in self.patterns:
                for f in matches(root.path, pat):
                    c.read_lines(f, self.id, lambda b, dev: self.line(c, b, dev, os.path.basename(f)[:-6]), root.device)
                    c.flush()
            for f in matches(root.path, "usage", "token-usage-*.jsonl"):
                c.read_lines(f, self.id, lambda b, dev: self.row(c, b, dev), root.device)

    def row(self, c, b, dev):
        """The monthly ledger has every call, also what the chats leave out: background memory calls and summing up a long chat."""
        d = obj(b)
        if d and d.get("id"):
            n = lambda k: num(d.get(k))
            use = max(0, n("inputTokens") - n("cachedTokens")), n("outputTokens"), n("cachedTokens")
            sid, ts = d.get("sessionId"), iso_ts(d.get("timestamp"))
            if not self.counted(c, sid, ts, use):
                c.usage(self.id, d["id"], sid, ts, d.get("model") or "unknown-qwen", *use, reasoning=n("thoughtsTokens"), device=dev)

    def counted(self, c, sid, ts, use, key=None) -> bool:
        """Is this call here already, from the other log? They share no id, so the same counts within two minutes are the same call."""
        return bool(ts and c.con.execute("SELECT 1 FROM usage WHERE tool=? AND sid=? AND inp=? AND out=? AND cread=? AND abs(ts-?)<120 AND h<>?",
                                         (self.id, sid, *use, ts, h64(self.id, key))).fetchone())

    def line(self, c, b, dev, fallback):
        d = obj(b)
        if not d or d.get("forkedFrom"):            # /branch copies the conversation so far
            return
        sid, ts, t, key = d.get("sessionId") or fallback, iso_ts(d.get("timestamp")), d.get("type"), d.get("uuid")
        cwd, parts = d.get("cwd"), sub(d, "message").get("parts")
        c.sess(self.id, sid, ts=ts, project=clean_project(cwd), project_path=cwd, device=dev)
        if t == "system" and d.get("subtype") == "custom_title":
            c.sess(self.id, sid, title=sub(d, "systemPayload").get("customTitle"), rank=3, latest=True, device=dev)
        elif t == "user" and not d.get("subtype") and not d.get("isSidechain"):
            text = text_of(parts)
            c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
            c.msg(self.id, key, sid, ts, "user", len(text), device=dev)
        elif t == "assistant":
            c.msg(self.id, key, sid, ts, "assistant", device=dev)
            for i, p in enumerate(dicts(parts)):
                call = sub(p, "functionCall")
                if call:
                    c.toolcall(self.id, call.get("id") or f"{key}:{i}", sid, ts, call.get("name"), device=dev)
            u = sub(d, "usageMetadata")
            n = lambda k: num(u.get(k))
            inp, out, think, cached = n("promptTokenCount"), n("candidatesTokenCount"), n("thoughtsTokenCount"), n("cachedContentTokenCount")
            if inp or out:
                if think and n("totalTokenCount") == inp + out + think:
                    out += think
                if not self.counted(c, sid, ts, (max(0, inp - cached), out, cached), key):
                    c.usage(self.id, key, sid, ts, d.get("model") or "unknown-qwen", max(0, inp - cached), out, cached, reasoning=think, device=dev)
