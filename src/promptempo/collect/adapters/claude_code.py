"""Claude Code: ~/.claude/projects/<encoded-cwd>/<session>.jsonl (subagents in <session>/subagents/).

Assistant lines carry message.usage with input / output / cache-read / cache-creation (5m and 1h)
tokens and speed ('fast'); the same message can appear on several lines while it streams.
"""
from __future__ import annotations

import os
import re

from ... import paths
from .. import auth
from ..base import Adapter, Root
from ..util import clean_project, dicts, first_line, iso_ts, matches, obj, strip_parents, sub

# Records that only repeat the conversation as raw API requests: no new information. Checked on the line
# start only, so the test is cheap and independent of JSON spacing.
SKIP_MARKERS = (b'"api-request', b'"prompt_snapshot"')
NOT_TYPED = ("<command-", "<local-command", "<task-notification", "<system-reminder", "<bash-", "Caveat:",
             "[Request interrupted", "<user-prompt-submit-hook")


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
            base = root.path / "projects"
            for f in matches(base, "**", "*.jsonl"):
                rel = os.path.relpath(f, base).split(os.sep)
                if len(rel) < 2:
                    continue
                ctx = {"proj": dir_project(rel[0]), "sid": rel[1].split(".")[0], "device": root.device}
                c.read_lines(f, self.id, lambda b, x: self.line(c, b, x), ctx)
                c.flush()
        auth.read_hook_log(c, self.id)

    def line(self, c, b: bytes, ctx):
        head = b[:400]
        if any(m in head for m in SKIP_MARKERS):
            return
        if not (b'"usage"' in b or b'"user"' in head or b'"assistant"' in head or b'title"' in b or b'"session-owner"' in head):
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
        elif t == "session-owner":
            c.sess(self.id, sid, project=proj, account=auth.named_in_a_log(d.get("accountUuid")), device=dev)
        elif t in ("user", "assistant"):
            c.sess(self.id, sid, ts=ts, project=proj, project_path=cwd, device=dev)
            m = sub(d, "message")
            if d.get("uuid"):
                role, chars = t, None
                if t == "user":
                    content = m.get("content")
                    if d.get("isMeta"):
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
