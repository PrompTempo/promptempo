"""Kimi Code and the older kimi-cli (experimental), both as wire.jsonl event logs.

  ~/.kimi-code/sessions/<wd>/<session>/agents/<agent>/wire.jsonl   ($KIMI_CODE_HOME, times in ms)
      usage.record {model, usage, usageScope: 'turn'}, turn.prompt, context.append_loop_event
  ~/.kimi/sessions/<md5 of cwd>/<session>/wire.jsonl                ($KIMI_SHARE_DIR, times in seconds)
      {"message": {"type": StatusUpdate | TurnBegin | ToolCall | SubagentEvent, "payload"}}
Input excludes cache, output includes reasoning. The old log doesn't name the model.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, matches, obj, read_small, sub, text_of


class Kimi(Adapter):
    id, name, vendor = "kimi", "Kimi Code", "Moonshot AI"
    experimental = True
    patterns = ("sessions/**/wire.jsonl",)

    def default_roots(self):
        env = lambda var, d: Path(os.environ[var]).expanduser() if os.environ.get(var) else paths.HOME / d
        return [Root(env("KIMI_CODE_HOME", ".kimi-code")), Root(env("KIMI_SHARE_DIR", ".kimi"), label="kimi-cli")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            where = self.folders(root.path)
            for f in matches(root.path, "sessions", "**", "wire.jsonl"):
                parts = os.path.relpath(f, root.path / "sessions").split(os.sep)
                if len(parts) < 3:
                    continue
                sid, cwd, agent = parts[1], where.get(parts[1]) or where.get(parts[0]), "/".join(parts[2:-1])
                c.sess(self.id, sid, project=clean_project(cwd), project_path=cwd, device=root.device)
                state = Path(root.path, "sessions", parts[0], sid, "state.json")
                if state.exists():
                    with c.changed_file(state, self.id) as data:
                        c.sess(self.id, sid, title=(obj(data) or {}).get("title"), rank=3, latest=True, device=root.device)
                info = obj(read_small(state)) or {}
                began = any_ts(info.get("createdAt")) if info.get("forkedFrom") else None       # a fork starts with a copy of the original's log
                c.read_lines(f, self.id, lambda b, x: self.line(c, b, x), {"sid": sid, "agent": agent, "device": root.device, "n": 0, "began": began})
                c.flush()

    @staticmethod
    def folders(root: Path) -> dict:
        """Session id, or md5 of the folder for the old CLI -> working directory."""
        out = {str(d.get("sessionId")): d.get("workDir") for d in dicts([obj(ln) for ln in read_small(root / "session_index.jsonl").splitlines()])}
        for w in dicts((obj(read_small(root / "kimi.json")) or {}).get("work_dirs")):
            if isinstance(w.get("path"), str):
                out[hashlib.md5(w["path"].encode("utf-8", "replace")).hexdigest()] = w["path"]
        return out

    def line(self, c, b, ctx):
        d = obj(b)
        if not d:
            return
        if isinstance(d.get("message"), dict):
            return self.old(c, d["message"], any_ts(d.get("timestamp")), ctx)
        t, sid, dev, ts = d.get("type"), ctx["sid"], ctx["device"], any_ts(d.get("time"))
        if ts and ctx["began"] and ts <= ctx["began"]:
            return
        key = f"{sid}:{ctx['agent']}:{d.get('time')}"
        if ts:
            c.sess(self.id, sid, ts=ts, device=dev)
        if t == "usage.record" and d.get("usageScope", "turn") == "turn":
            u = sub(d, "usage")
            c.usage(self.id, f"{key}:{u.get('output')}:{u.get('inputCacheRead')}", sid, ts, str(d.get("model") or "unknown-kimi").removeprefix("kimi-code/"),
                    u.get("inputOther"), u.get("output"), u.get("inputCacheRead"), u.get("inputCacheCreation"), device=dev)
            c.msg(self.id, f"{key}:a", sid, ts, "assistant", device=dev)
        elif t == "turn.prompt" and ctx["agent"].endswith("main"):
            text = text_of(d.get("input"))
            c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
            c.msg(self.id, f"{key}:u", sid, ts, "user", len(text), device=dev)
        elif t == "context.append_loop_event" and sub(d, "event").get("type") == "tool.call":
            e = sub(d, "event")
            c.toolcall(self.id, f"{sid}:{e.get('toolCallId') or e.get('id') or key}", sid, ts, e.get("name"), device=dev)

    def old(self, c, m, ts, ctx):
        t, p, sid, dev = m.get("type"), sub(m, "payload"), ctx["sid"], ctx["device"]
        if ts:
            c.sess(self.id, sid, ts=ts, device=dev)
        if t == "SubagentEvent":
            self.old(c, sub(p, "event"), ts, {**ctx, "agent": "sub"})
        elif t == "StatusUpdate" and sub(p, "token_usage"):
            u, mid = sub(p, "token_usage"), p.get("message_id") or f"{sid}:{ts}"
            c.usage(self.id, mid, sid, ts, "kimi-for-coding", u.get("input_other"), u.get("output"), u.get("input_cache_read"),
                    u.get("input_cache_creation"), device=dev)
            c.msg(self.id, f"{mid}:a", sid, ts, "assistant", device=dev)
        elif t == "TurnBegin" and ctx["agent"] != "sub":
            text = text_of(p.get("user_input"))
            c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
            c.msg(self.id, f"{sid}:{ts}:u", sid, ts, "user", len(text), device=dev)
        elif t == "ToolCall":
            c.toolcall(self.id, f"{sid}:{p.get('id') or ts}", sid, ts, sub(p, "function").get("name"), device=dev)
