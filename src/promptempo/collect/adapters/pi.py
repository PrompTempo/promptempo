"""Pi and OpenClaw (experimental), which share one transcript format.

  ~/.pi/agent/sessions/<cwd>/*.jsonl          ($PI_CODING_AGENT_DIR, $PI_CODING_AGENT_SESSION_DIR; ~/.omp too)
  ~/.openclaw/agents/<agent>/sessions/*.jsonl*  ($OPENCLAW_STATE_DIR), and since 2026.9
  ~/.openclaw/agents/<agent>/agent/openclaw-agent.sqlite, table transcript_events
Entries: {type: 'session', id, cwd}, {type: 'session_info', name} and {type: 'message', id, timestamp,
message: {role, content, model, responseId?, usage: {input, output, cacheRead, cacheWrite, reasoning?,
cost: {total}}}}. Input excludes cache, output includes reasoning. Forks copy entries with their ids.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, bare_model, clean_project, dicts, first_line, matches, obj, sub, text_of, unzstd


class Transcripts(Adapter):
    experimental = True

    def entry(self, c, d, ctx):
        t, dev = d.get("type"), ctx["device"]
        if t == "session":
            ctx["sid"] = str(d.get("id") or ctx["sid"])
            cwd = d.get("cwd")
            return c.sess(self.id, ctx["sid"], ts=any_ts(d.get("timestamp")), project=clean_project(cwd), project_path=cwd, device=dev)
        sid, m = ctx["sid"], sub(d, "message")
        ts = any_ts(m.get("timestamp") or d.get("timestamp"))
        key = f"{d.get('id')}:{d.get('timestamp')}"
        if t == "session_info":
            c.sess(self.id, sid, title=d.get("name"), rank=3, latest=True, device=dev)
        elif t == "model_change":
            ctx["model"] = d.get("modelId") or d.get("model") or ctx.get("model")
        elif t == "message" and m.get("role") == "user":
            text = text_of(m.get("content"))
            c.sess(self.id, sid, ts=ts, title=first_line(text), rank=1, device=dev)
            c.msg(self.id, key, sid, ts, "user", len(text), device=dev)
        elif t == "message" and m.get("role") == "assistant":
            c.sess(self.id, sid, ts=ts, device=dev)
            c.msg(self.id, key, sid, ts, "assistant", device=dev)
            for i, b in enumerate(dicts(m.get("content"))):
                if b.get("type") == "toolCall":
                    c.toolcall(self.id, b.get("id") or f"{key}:{i}", sid, ts, b.get("name"), device=dev)
            self.spend(c, m.get("responseId") or key, sid, ts, m.get("model") or ctx.get("model"), sub(m, "usage"), dev)
        elif t in ("compaction", "branch_summary", "usage"):
            self.spend(c, key, sid, ts, d.get("model") or ctx.get("model"), sub(d, "usage"), dev)

    def spend(self, c, key, sid, ts, model, u, dev):
        if any(u.get(k) for k in ("input", "output", "cacheRead", "cacheWrite")):
            c.usage(self.id, key, sid, ts, bare_model(model) or f"unknown-{self.id}", u.get("input"), u.get("output"), u.get("cacheRead"),
                    u.get("cacheWrite"), 0, reasoning=u.get("reasoning"), ext_cost=sub(u, "cost").get("total"), device=dev)

    def jsonl(self, c, f, device):
        name = os.path.basename(f).split(".jsonl")[0]
        row = c.con.execute("SELECT sid FROM sessions WHERE tool=? AND meta LIKE ?", (self.id, f'%"file": "{name}"%')).fetchone()
        ctx = {"sid": row[0] if row else name, "device": device}

        def line(b, x):
            d = obj(b)
            if d:
                self.entry(c, d, x)
        c.read_lines(f, self.id, line, ctx)
        if (self.id, ctx["sid"]) in c.S and ctx["sid"] != name:
            c.sess(self.id, ctx["sid"], meta={"file": name})        # so a later run knows whose log this is
        c.flush()


class Pi(Transcripts):
    id, name, vendor = "pi", "Pi", "Earendil"
    patterns = ("**/*.jsonl",)

    def default_roots(self):
        if os.environ.get("PI_CODING_AGENT_SESSION_DIR"):
            return [Root(Path(os.environ["PI_CODING_AGENT_SESSION_DIR"]).expanduser())]
        if os.environ.get("PI_CODING_AGENT_DIR"):
            return [Root(Path(os.environ["PI_CODING_AGENT_DIR"]).expanduser() / "sessions")]
        return [Root(paths.HOME / ".pi" / "agent" / "sessions"), Root(paths.HOME / ".omp" / "agent" / "sessions", label="oh-my-pi")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in sorted(matches(root.path, "**", "*.jsonl"), key=os.path.basename):     # by date, so a fork's copies stay with the original
                self.jsonl(c, f, root.device)


class OpenClaw(Transcripts):
    id, name, vendor = "openclaw", "OpenClaw", "OpenClaw"
    patterns = ("agents/*/sessions/*.jsonl*", "agents/*/agent/openclaw-agent.sqlite")

    def default_roots(self):
        if os.environ.get("OPENCLAW_STATE_DIR"):
            return [Root(Path(os.environ["OPENCLAW_STATE_DIR"]).expanduser())]
        return [Root(paths.HOME / ".openclaw"), Root(paths.HOME / ".clawdbot", label="clawdbot")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in matches(root.path, "agents", "*", "agent", "openclaw-agent.sqlite"):
                with c.changed_db(f, self.id) as (con, since):
                    if con:
                        self.events(c, con, since, root.device)
                c.flush()
            for f in matches(root.path, "agents", "*", "sessions", "*.jsonl*"):
                if not f.endswith(".lock"):
                    self.jsonl(c, f, root.device)

    def events(self, c, con, since, dev):
        ctxs: dict = {}
        zstd = "event_zstd" if any(r[1] == "event_zstd" for r in con.execute("PRAGMA table_info(transcript_events)")) else "NULL"     # 2026.9 has none
        for sid, text, packed in con.execute(f"SELECT session_id, event_json, {zstd} FROM transcript_events WHERE created_at>=? "
                                             "ORDER BY session_id, seq", (int(since * 1000),)):
            d = obj(text if text is not None else unzstd(packed))
            if d:
                ctx = ctxs.setdefault(sid, {"sid": sid, "device": dev})
                self.entry(c, d, ctx)
                ctx["sid"] = sid
