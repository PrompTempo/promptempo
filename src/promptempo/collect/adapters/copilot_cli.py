"""GitHub Copilot CLI (experimental): ~/.copilot/session-state/<id>/events.jsonl ($COPILOT_HOME).

Each line is {type, id, timestamp, data}. Prompts are user.message, replies assistant.message, tools
tool.execution_start. Tokens come from session.usage_record (newer, one per call, with compaction only in
session.compaction_complete) or session.shutdown (older, running totals per model). session-store.db fills in sessions whose log has neither.
Input includes cache reads and writes, output includes reasoning. 1e11 nano-AIU is one dollar.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, first_line, iso_ts, matches, num, obj, sub

NANO_AIU = 1e11


class CopilotCLI(Adapter):
    id, name, vendor = "copilot-cli", "Copilot CLI", "GitHub"
    experimental = True
    patterns = ("session-state/*/events.jsonl", "session-store.db")

    def default_roots(self):
        home = os.environ.get("COPILOT_HOME")
        return [Root(Path(home).expanduser() if home else paths.HOME / ".copilot")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in matches(root.path, "session-state", "*", "events.jsonl"):
                sid = f.split(os.sep)[-2]
                was = self.saved(c, sid)
                ctx = {"sid": sid, "model": was.get("model"), "records": was.get("usage") == "records", "device": root.device}
                c.read_lines(f, self.id, lambda b, x: self.line(c, b, x), ctx)
                c.flush()
            db = root.path / "session-store.db"
            if db.exists():
                self.store(c, db, root.device)

    @staticmethod
    def split(u):
        """(uncached input, output, cache read, cache write, reasoning) from a camelCase usage block."""
        n = lambda k: num(u.get(k))
        cr, cw = n("cacheReadTokens"), n("cacheWriteTokens")
        return max(0, n("inputTokens") - cr - cw), n("outputTokens"), cr, cw, n("reasoningTokens")

    def line(self, c, b, ctx):
        e = obj(b)
        if not e:
            return
        t, d, sid, dev, ts = e.get("type"), sub(e, "data"), ctx["sid"], ctx["device"], iso_ts(e.get("timestamp"))
        if t == "session.start":
            cwd = sub(d, "context").get("cwd")
            ctx["model"] = d.get("selectedModel") or ctx["model"]
            c.sess(self.id, sid, ts=any_ts(d.get("startTime")) or ts, project=clean_project(cwd), project_path=cwd, device=dev,
                   meta={"model": ctx["model"]})
        elif t == "session.model_change" and d.get("newModel") not in (None, "auto"):
            ctx["model"] = d["newModel"]
            c.sess(self.id, sid, meta={"model": ctx["model"]}, device=dev)
        elif t == "user.message":
            if str(d.get("source") or "").startswith(("skill-", "agent-")) or d.get("isAutopilotContinuation") or d.get("agentAuthored"):
                return
            text = d.get("content") if isinstance(d.get("content"), str) else ""
            c.sess(self.id, sid, ts=ts, title=first_line(text), rank=1, device=dev)
            c.msg(self.id, e.get("id") or f"{sid}:{ts}", sid, ts, "user", len(text), device=dev)
        elif t == "assistant.message":
            ctx["model"] = d.get("model") or ctx["model"]
            c.sess(self.id, sid, ts=ts, device=dev)
            c.msg(self.id, d.get("messageId") or e.get("id"), sid, ts, "assistant", device=dev)
        elif t == "tool.execution_start":
            name = f"mcp__{d['mcpServerName']}__{d.get('mcpToolName')}" if d.get("mcpServerName") else d.get("toolName")
            c.toolcall(self.id, d.get("toolCallId") or e.get("id"), sid, ts, name, device=dev)
        elif t == "session.usage_record":
            u, acc = sub(d, "usage"), sub(d, "usage", "accounting")
            if not ctx["records"]:
                ctx["records"] = True
                c.sess(self.id, sid, meta={"usage": "records"}, device=dev)
            inp, out, cr, cw, rs = self.split(u)
            nano = sub(u, "copilotUsage").get("totalNanoAiu")
            key = f"{acc.get('sourceSessionId') or sid}:{acc.get('sequence')}" if acc.get("sequence") is not None else e.get("id")
            c.usage(self.id, key, sid, ts, u.get("model") or ctx["model"] or "unknown-copilot", inp, out, cr, cw, 0, reasoning=rs,
                    ext_cost=num(nano) / NANO_AIU if nano else None, device=dev)
        elif t == "session.compaction_complete" and ctx["records"] and sub(d, "compactionTokensUsed"):
            u = sub(d, "compactionTokensUsed")          # summing up a long chat is billed, but gets no usage record
            inp, out, cr, cw, rs = self.split(u)
            nano = sub(u, "copilotUsage").get("totalNanoAiu") or u.get("totalNanoAiu")
            c.usage(self.id, f"{sid}:compaction:{d.get('compactionAttemptId') or e.get('id')}", sid, ts, u.get("model") or ctx["model"] or "unknown-copilot",
                    inp, out, cr, cw, 0, reasoning=rs, ext_cost=num(nano) / NANO_AIU if nano else None, device=dev)
        elif t == "session.shutdown" and not ctx["records"]:
            c.sess(self.id, sid, ts=ts, meta={"usage": "totals"}, device=dev)
            for model, m in sub(d, "modelMetrics").items():
                inp, out, cr, cw, rs = self.split(sub(m, "usage"))
                nano = m.get("totalNanoAiu") if isinstance(m, dict) else None
                c.cumulative(self.id, sid, ts, model, inp, out, cr, cw, rs, ext_cost=num(nano) / NANO_AIU if nano else None, device=dev, per_model=True)

    def store(self, c, db, dev):
        with c.changed_db(db, self.id) as (con, _):
            if not con:
                return
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "sessions" in tables:
                for sid, cwd, title, a, b in con.execute("SELECT id, cwd, summary, created_at, updated_at FROM sessions"):
                    c.sess(self.id, sid, ts=any_ts(a), project=clean_project(cwd), project_path=cwd, title=title, rank=3, latest=True, device=dev)
                    c.sess(self.id, sid, ts=any_ts(b), device=dev)
            if "assistant_usage_events" not in tables:
                return
            from_log = {s for (s,) in c.con.execute("SELECT sid FROM sessions WHERE tool=? AND meta LIKE '%\"usage\":%'", (self.id,))}
            for rid, sid, model, inp, out, cr, cw, rs, nano, at in con.execute(
                    "SELECT id, session_id, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, "
                    "total_nano_aiu, created_at FROM assistant_usage_events"):
                if sid not in from_log:
                    c.usage(self.id, f"store:{rid}", sid, any_ts(at), model, max(0, num(inp) - num(cr) - num(cw)), out, cr, cw, 0,
                            reasoning=rs, ext_cost=num(nano) / NANO_AIU if nano else None, device=dev)
