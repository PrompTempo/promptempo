"""OpenAI Codex CLI (experimental): $CODEX_HOME/sessions/YYYY/MM/DD/rollout-*.jsonl (default ~/.codex).

Codex compresses files older than a week to .jsonl.zst. Each line is {"timestamp", "type", "payload"}:
  session_meta  payload.id, cwd, forked_from_id?, parent_thread_id?, session_id? (the root thread)
  turn_context  payload.model
  event_msg     user_message | agent_message, or in newer "paginated" files item_completed with
                item.type UserMessage | AgentMessage; token_count with info.last_token_usage
                {input_tokens, cached_input_tokens, cache_write_input_tokens, output_tokens,
                reasoning_output_tokens} and info.total_token_usage
  response_item function_call / custom_tool_call / local_shell_call with a name
Input includes cached and cache-write tokens, output includes reasoning. The same token_count can be
written twice, and a fork starts with a copy of its parent's log, so usage is keyed by the thread the
history came from plus the running total.
"""
from __future__ import annotations

import os
import re

from ... import paths
from ..base import Adapter, Root
from ..util import clean_project, first_line, iso_ts, matches, num, obj, sub, text_of, unzstd

UUID = re.compile(r"([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})")
INJECTED = ("<environment_context>", "<user_instructions>", "<turn_aborted>")


class Codex(Adapter):
    id, name, vendor = "codex", "Codex CLI", "OpenAI"
    experimental = True
    patterns = ("sessions/**/*.jsonl", "sessions/**/*.jsonl.zst", "archived_sessions/**/*.jsonl", "archived_sessions/**/*.jsonl.zst")

    def default_roots(self):
        main, usual = paths.codex_dir(), paths.HOME / ".codex"
        more = [d for d in [usual] if d != main and d.exists()]
        return [Root(d) for d in [main, *more]] + [Root(d, label=d.name, account=(f"dir:{d.name.lstrip('.')}", None))
                                                   for d in paths.siblings(".codex", "sessions") if d != main]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for pat in self.patterns:
                for f in sorted(matches(root.path, pat)):
                    if f.endswith(".zst") and os.path.exists(f[:-4]):
                        continue
                    self.file(c, f, root.device)
            titles = root.path / "session_index.jsonl"
            if titles.exists():
                c.read_lines(titles, self.id, lambda b, _: self.title(c, b, root.device))
            c.flush()

    def file(self, c, f, device):
        m = UUID.search(os.path.basename(f))
        sid = m.group(1) if m else os.path.basename(f).split(".jsonl")[0]
        was = self.saved(c, sid)
        ctx = {"sid": sid, "model": was.get("model"), "root": was.get("root") or sid, "agent": was.get("agent"), "device": device}
        if f.endswith(".zst"):
            with c.changed_file(f, self.id) as data:
                text = unzstd(data) if data else b""
                if text is None:
                    c.unmark(f)       # read it once a decoder is installed
                    c.log.append("codex: compressed sessions were skipped: pip install zstandard")
                for ln in (text or b"").splitlines():
                    self.line(c, ln, ctx)
        else:
            c.read_lines(f, self.id, lambda b, x: self.line(c, b, x), ctx)
        c.flush()

    def title(self, c, b, dev):
        d = obj(b)
        if d and isinstance(d.get("id"), str) and d.get("thread_name") and c.con.execute(
                "SELECT 1 FROM sessions WHERE tool=? AND sid=?", (self.id, d["id"])).fetchone():
            c.sess(self.id, d["id"], title=d["thread_name"], rank=3, latest=True, device=dev)

    def line(self, c, b, ctx):
        d = obj(b)
        if not d:
            return
        t, p, stamp, dev = d.get("type"), sub(d, "payload"), d.get("timestamp"), ctx["device"]
        ts, sid, root, pt = iso_ts(stamp), ctx["sid"], ctx["root"], p.get("type")
        if t == "session_meta":
            if ctx.get("meta"):
                return              # a fork repeats its parent's header after its own
            ctx["meta"] = True
            sid = ctx["sid"] = str(p.get("id") or sid)
            parent = p.get("forked_from_id") or p.get("parent_thread_id") or sub(p, "source", "subagent", "thread_spawn").get("parent_thread_id")
            ctx["root"] = (self.saved(c, parent).get("root") or parent) if parent else p.get("session_id") or sid
            ctx["agent"] = p.get("thread_source") == "subagent" or bool(sub(p, "source", "subagent"))
            cwd = p.get("cwd")
            c.sess(self.id, sid, ts=iso_ts(p.get("timestamp")) or ts, project=clean_project(cwd), project_path=cwd, device=dev,
                   meta={"root": ctx["root"], **({"agent": True} if ctx["agent"] else {})})
        elif t == "turn_context":
            if p.get("model"):
                ctx["model"] = p["model"]
                c.sess(self.id, sid, meta={"model": p["model"]}, device=dev)
        elif t == "event_msg":
            item = sub(p, "item") if pt == "item_completed" else {}
            if pt == "user_message" or item.get("type") == "UserMessage":
                text = p["message"] if isinstance(p.get("message"), str) else text_of(item.get("content"), ("text", "Text", "input_text", None))
                if text.lstrip().startswith(INJECTED):
                    return
                c.sess(self.id, sid, ts=ts, title=first_line(text), rank=1, device=dev)
                if ctx["agent"]:
                    return              # the main agent wrote it
                c.msg(self.id, f"{root}:u:{item.get('id') or stamp}:{len(text)}", sid, ts, "user", len(text), device=dev)
            elif pt == "agent_message" or item.get("type") == "AgentMessage":
                c.msg(self.id, f"{root}:a:{item.get('id') or stamp}", sid, ts, "assistant", device=dev)
            elif pt == "token_count":
                self.tokens(c, sub(p, "info"), ctx, ts, stamp)
        elif t == "response_item" and pt in ("function_call", "custom_tool_call", "local_shell_call"):
            c.toolcall(self.id, f"{root}:{p.get('call_id') or p.get('id') or stamp}", sid, ts,
                       p.get("name") or ("shell" if pt == "local_shell_call" else None), device=dev)

    def tokens(self, c, info, ctx, ts, stamp):
        last, total = sub(info, "last_token_usage"), sub(info, "total_token_usage")
        n = lambda k: num(last.get(k))
        inp, cached, write, out = n("input_tokens"), n("cached_input_tokens"), n("cache_write_input_tokens"), n("output_tokens")
        if not inp and not out:
            return              # no usage yet, or a context-overflow marker
        c.sess(self.id, ctx["sid"], ts=ts, device=ctx["device"])
        key = f"{ctx['root']}:{total.get('total_tokens') or stamp}:{inp}:{cached}:{out}"
        c.usage(self.id, key, ctx["sid"], ts, ctx["model"] or "unknown-codex", max(0, inp - cached - write), out, cached, write, 0,
                reasoning=n("reasoning_output_tokens"), device=ctx["device"])
