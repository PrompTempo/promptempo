"""Claude Code: ~/.claude/projects/<encoded-cwd>/<session>.jsonl (subagents in <session>/subagents/).

Assistant lines carry message.usage with input / output / cache-read / cache-creation (5m and 1h)
tokens and speed ('fast'); the same message can appear on several lines while it streams.
"""
from __future__ import annotations

import os
import re

from ... import paths
from ...db import h64
from .. import auth, claude_deleted
from ..base import Adapter, Root
from ..util import clean_project, dicts, first_line, iso_ts, matches, num, obj, strip_parents, sub

# Records that only repeat the conversation as raw API requests: no new information. Checked on the line
# start only, so the test is cheap and independent of JSON spacing.
SKIP_MARKERS = (b'"api-request', b'"prompt_snapshot"')
NOT_TYPED = ("<command-", "<local-command", "<task-notification", "<system-reminder", "<bash-", "Caveat:",
             "[Request interrupted", "<user-prompt-submit-hook")

LATE = 3600             # seconds from a session's start to its first reply; later, an earlier part of it is missing


def prompt_text(content):
    """Text of a prompt the user typed, or None for harness-generated user messages."""
    if isinstance(content, list):
        texts = [str(b.get("text") or "") for b in dicts(content) if b.get("type") == "text"]
        media = any(b.get("type") in ("image", "document") for b in dicts(content))
        if not texts and not media:
            return None
        content = "\n".join(texts)
    if not isinstance(content, str):
        return None
    if content.lstrip().startswith(NOT_TYPED):
        return None
    return content


def plain_model(name) -> str:
    """'claude-opus-5-5[1m]' and 'claude-haiku-4-5-20251001' under the name both the replies and the totals use."""
    return re.sub(r"(\[[^]]*\]|-\d{8})+$", "", str(name or "?"))


def dir_project(dirname: str) -> str:
    """Fallback when no cwd is logged. Claude Code writes every sign in a path as a dash:
    '-home-me-Desktop-projects-Foo' or 'C--Users-me-Desktop-projects-Foo' -> 'Foo'."""
    home = re.sub(r"[^A-Za-z0-9]", "-", str(paths.HOME))
    p = dirname[len(home):] if dirname.startswith(home) else re.sub(r"^(?:[A-Za-z]-)?-(?:home|Users)-[^-]+", "", dirname)
    return strip_parents(p.strip("-"), "-") or "~ (home)"


class ClaudeCode(Adapter):
    id, name, vendor = "claude-code", "Claude Code", "Anthropic"
    patterns = ("projects/**/*.jsonl",)

    def default_roots(self):
        """The usual folder, ~/.config/claude (some versions), and one per extra account (~/.claude-work)."""
        roots, seen = [Root(paths.claude_dir())], set()
        for d in (paths.HOME / ".claude", paths.HOME / ".config" / "claude"):
            if d != roots[0].path and d.exists():
                roots.append(Root(d))
        roots += [Root(d, label=d.name, account=auth.folder_account(d)) for d in paths.siblings(".claude", "projects") if d != roots[0].path]
        out = []
        for r in roots:             # accounts can share history by linking projects/ to one place
            real = os.path.realpath(r.path / "projects")
            if real not in seen:
                seen.add(real)
                out.append(r)
        links = [os.path.realpath(r.path / "projects") for r in roots]
        for r in out:
            if links.count(os.path.realpath(r.path / "projects")) > 1:
                r.account = None    # shared, so the folder says nothing about the account
        return out

    def collect(self, c):
        for root in self.roots(c.cfg):
            base, logs, changed = root.path / "projects", {}, {}
            for f in matches(base, "**", "*.jsonl"):
                rel = os.path.relpath(f, base).split(os.sep)
                if len(rel) < 2:
                    continue
                ctx = {"proj": dir_project(rel[0]), "sid": rel[1].split(".")[0], "device": root.device}
                c.read_lines(f, self.id, lambda b, x: self.line(c, b, x), ctx)
                c.flush()
                if len(rel) == 2:
                    logs[ctx["sid"]] = f
                if ctx.get("began"):
                    changed[ctx["began"]] = root.device
            for began, device in changed.items():
                self.unlogged(c, began, logs, device)
            c.flush()
        claude_deleted.collect(c, prompt_text, plain_model)
        auth.read_hook_log(c, self.id)

    def unlogged(self, c, began, logs, device):
        """What a session cost beyond its logged replies: summing up a long chat (/compact) is billed, but only shows up in the
        session's own running total (cost-state). A fork goes on from its parent's total and start time, sometimes without its
        parent's replies: then its difference says nothing, and nobody's does once one of their logs is gone. A parent whose log
        was deleted before its total was read can't be asked, but then the first reply comes long after the total began."""
        family = [sid for (sid,) in c.con.execute("SELECT sid FROM sessions WHERE tool=? AND meta LIKE ?", (self.id, f'%"began": "{began}"%'))]
        if not family or any(sid not in logs for sid in family):
            return
        agents: dict = {}
        for sid in family:
            for f in matches(logs[sid][:-6], "**", "*.jsonl"):
                agents |= self.replies(f)[0]
        read = [self.replies(logs[sid]) for sid in family]
        first = min((ts for replies, _ in read for *_, ts in replies.values()), default=0)
        if began.isdigit() and first > int(began) / 1000 + LATE:
            return
        known = {h64(self.id, key) for replies in (agents, *(r for r, _ in read)) for key in replies}
        rows = c.con.execute(f"SELECT h, model FROM usage WHERE tool=? AND sid IN ({','.join('?' * len(family))})", (self.id, *family))
        if any(h not in known and h != h64(self.id, f"{began}:unlogged:{model}") for h, model in rows):
            return              # replies from a log that's gone, such as a subagent's, would be counted again
        most: dict = {}
        for replies, total in read:
            if total and (not replies or min(ts for *_, ts in replies.values()) == first):
                for name in total:
                    t, model = sub(total, name), plain_model(name)
                    logged = [sum(n) for n in zip([0] * 4, *(u for of, u, _ in (agents | replies).values() if of == model))]
                    used = [num(t.get(k)) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")]
                    most[model] = [max(0, had, a - n) for had, a, n in zip(most.get(model, [0] * 4), used, logged)]
        when = max((ts for replies, _ in read for *_, ts in replies.values()), default=None)
        for model, (inp, out, cr, cw) in most.items():
            if inp or out or cr or cw:          # the same key every time: a later, larger difference replaces this one
                c.usage(self.id, f"{began}:unlogged:{model}", family[0], when, model, inp, out, cr, cw, speed="sum", device=device)

    @staticmethod
    def replies(f) -> tuple[dict, dict]:
        """({reply: (model, tokens, time)}, the last running total) in a log."""
        kinds = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        found, total = {}, {}
        with open(f, "rb") as lines:
            for b in lines:
                d = obj(b) if b'"usage"' in b or b'"cost-state"' in b[:400] else None
                m, u = sub(d, "message"), sub(d, "message", "usage")
                if d and d.get("type") == "cost-state":
                    total = sub(d, "modelUsage")
                elif u and d.get("type") == "assistant":
                    found[f"{m.get('id')}|{d.get('requestId')}"] = (plain_model(m.get("model")), [num(u.get(k)) for k in kinds], iso_ts(d.get("timestamp")) or 0)
        return found, total

    def line(self, c, b: bytes, ctx):
        head = b[:400]
        if any(m in head for m in SKIP_MARKERS):
            return
        if not (b'"usage"' in b or b'"user"' in head or b'"assistant"' in head or b'title"' in b or b'"session-owner"' in head or b'"cost-state"' in head):
            return
        d = obj(b)
        if not d:
            return
        t, sid, dev = d.get("type"), d.get("sessionId") or ctx["sid"], ctx["device"]
        ts = iso_ts(d.get("timestamp"))
        cwd = d.get("cwd")
        proj = clean_project(cwd) if cwd else ctx["proj"]
        if t == "ai-title" and d.get("aiTitle"):
            c.sess(self.id, sid, project=proj, title=d["aiTitle"], rank=2, latest=True, device=dev)
        elif t == "custom-title" and d.get("customTitle"):
            c.sess(self.id, sid, project=proj, title=d["customTitle"], rank=3, latest=True, device=dev)
        elif t == "cost-state":
            ctx["began"] = f"{d.get('startTime') or sid}"
            c.sess(self.id, sid, project=proj, meta={"began": ctx["began"]}, device=dev)
        elif t == "session-owner":
            c.sess(self.id, sid, project=proj, account=auth.named_in_a_log(d.get("accountUuid")), device=dev)
        elif t in ("user", "assistant"):
            c.sess(self.id, sid, ts=ts, project=proj, project_path=cwd, device=dev)
            m = sub(d, "message")
            if d.get("uuid"):
                role, chars = t, None
                if t == "user":
                    content = m.get("content")
                    if d.get("isMeta") or d.get("isCompactSummary"):
                        role = "meta"
                    elif d.get("toolUseResult") is not None or (isinstance(content, list) and content and isinstance(content[0], dict)
                                                                 and content[0].get("type") == "tool_result"):
                        role = "tool"
                    elif d.get("isSidechain"):
                        role = "agent"            # main agent prompting a subagent
                    else:
                        text = prompt_text(content)
                        if text is None:
                            role = "meta"
                        else:
                            chars = len(text)
                            if not text.lstrip().startswith("<"):
                                c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, d["uuid"], sid, ts, role, chars, device=dev)
            if t == "assistant":
                for blk in dicts(m.get("content")):
                    if blk.get("type") in ("tool_use", "server_tool_use") and blk.get("id"):
                        c.toolcall(self.id, blk["id"], sid, ts, blk.get("name"), device=dev)
            u = sub(m, "usage")
            if t == "assistant" and u and m.get("model") != "<synthetic>":
                cc = sub(u, "cache_creation")
                c5, c1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
                if c5 is None and c1 is None:
                    c5, c1 = u.get("cache_creation_input_tokens") or 0, 0
                c.usage(self.id, f"{m.get('id')}|{d.get('requestId')}", sid, ts, m.get("model") or "?",
                        u.get("input_tokens"), u.get("output_tokens"), u.get("cache_read_input_tokens"), c5, c1,
                        speed=u.get("speed"), device=dev)
