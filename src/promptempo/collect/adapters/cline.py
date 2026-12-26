"""Cline, Roo Code and Kilo Code (experimental): VS Code extensions that keep one folder per task in
<editor User>/globalStorage/<extension-id>/tasks/<task-id>/ui_messages.json, in any VS Code-based editor.

ui_messages.json is a list of {ts (ms), type: 'say' | 'ask', say / ask, text}:
  say 'task' / 'user_feedback'   a prompt you typed
  say 'api_req_started'          text is JSON {tokensIn, tokensOut, cacheWrites, cacheReads, cost}; from Roo Code and Kilo
                                 Code also apiProtocol, and then tokensIn includes the cache
  say 'text' / 'completion_result'  a reply; Roo Code's first one is the prompt
  ask 'tool'                     text is JSON {tool: 'readFile', ...}
The model id isn't in this file, so the tool's own reported cost is used.

Two of them moved on, and the folder above now only holds their older tasks:
  Cline 4 and its CLI   ~/.cline/data/sessions/<id>/*.messages.json ($CLINE_DIR, $CLINE_DATA_DIR, $CLINE_SESSION_DATA_DIR):
                        {sessionId, messages: [{id, role, content, ts, modelInfo, metrics}]}, one file more per subagent, and
                        <id>.json with the title and folder. inputTokens includes the cache. outputTokens leaves reasoning
                        out, and nothing in the file says how much that was; cost, if there, includes it.
  Kilo Code 7 and its CLI   ~/.local/share/kilo/kilo.db, the same database as opencode, which it's built on.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, matches, num, obj, parsed, read_small, sub, text_of
from .opencode import OpenCode

EDITORS = ("Code", "Code - Insiders", "VSCodium", "Cursor", "Windsurf", "Antigravity", "Kiro", "Trae", "Positron")


class VSCodeAgentExtension(Adapter):
    experimental = True
    ext_id = ""

    def __init__(self, tool_id, name, vendor, ext_id):
        self.id, self.name, self.vendor, self.ext_id = tool_id, name, vendor, ext_id
        self.patterns = ("tasks/*/ui_messages.json",)

    def default_roots(self):
        return [Root(paths.vscode_user_dir(app) / "globalStorage" / self.ext_id, label=app) for app in EDITORS]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in matches(root.path, "tasks", "*", "ui_messages.json"):
                with c.changed_file(f, self.id) as data:
                    if msgs := dicts(parsed(data)):
                        self.task(c, f.split(os.sep)[-2], msgs, root)
                c.flush()

    def task(self, c, sid, msgs, root):
        dev = root.device
        c.sess(self.id, sid, meta={"editor": root.label}, device=dev)
        for i, m in enumerate(msgs):
            ts, kind = any_ts(m.get("ts")), m.get("say") or m.get("ask")
            key, text = f"{sid}:{m.get('ts')}:{i}", str(m.get("text") or "")
            if ts:
                c.sess(self.id, sid, ts=ts, device=dev)
            if kind == "text" and i == 0:
                kind = "task"
            if kind in ("task", "user_feedback"):
                if kind == "task":
                    c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, key, sid, ts, "user", len(text), device=dev)
            elif kind in ("text", "completion_result") and m.get("type") == "say":
                c.msg(self.id, key, sid, ts, "assistant", device=dev)
            elif kind == "api_req_started":
                info = obj(text) or {}
                if not any(info.get(k) for k in ("tokensIn", "tokensOut", "cacheReads", "cacheWrites")):
                    continue
                inp = num(info.get("tokensIn"))
                if info.get("apiProtocol"):
                    inp = max(0, inp - num(info.get("cacheReads")) - num(info.get("cacheWrites")))
                c.usage(self.id, key, sid, ts, info.get("model") or f"unknown-{self.id}", inp,
                        info.get("tokensOut"), info.get("cacheReads"), info.get("cacheWrites"), 0,
                        device=dev, ext_cost=info.get("cost"))
            elif kind == "tool" and m.get("type") == "ask":
                c.toolcall(self.id, key, sid, ts, (obj(text) or {}).get("tool"), device=dev)


def _env(name: str) -> Path | None:
    v = os.environ.get(name, "").strip()
    return Path(v).expanduser() if v else None


class Cline(VSCodeAgentExtension):
    def __init__(self, *a):
        super().__init__(*a)
        self.patterns += ("*/*.messages.json",)

    def default_roots(self):
        data = _env("CLINE_DATA_DIR") or (_env("CLINE_DIR") or paths.HOME / ".cline") / "data"
        return [Root(_env("CLINE_SESSION_DATA_DIR") or data / "sessions", label="sessions"), *super().default_roots()]

    def collect(self, c):
        super().collect(c)
        for root in self.roots(c.cfg):
            for f in matches(root.path, "*", "*.messages.json"):
                with c.changed_file(f, self.id) as data:
                    if d := obj(data):
                        self.session(c, d, f, root.device)
                c.flush()

    def session(self, c, d, f, dev):
        """A subagent's file is in the folder of the session that started it, and counts as part of that."""
        sid = os.path.basename(os.path.dirname(f))
        info = obj(read_small(os.path.join(os.path.dirname(f), f"{sid}.json"))) or {}
        cwd, own = info.get("workspace_root") or info.get("cwd"), os.path.basename(f) == f"{sid}.messages.json"
        c.sess(self.id, sid, ts=any_ts(info.get("started_at")), project=clean_project(cwd), project_path=cwd,
               title=first_line(str(sub(info, "metadata").get("title") or info.get("prompt") or "")), rank=1, device=dev)
        for i, m in enumerate(dicts(d.get("messages"))):
            ts, key, text = any_ts(m.get("ts")), m.get("id") or f"{sid}:{os.path.basename(f)}:{i}", text_of(m.get("content"))
            c.sess(self.id, sid, ts=ts, device=dev)
            if m.get("role") == "assistant":
                c.msg(self.id, key, sid, ts, "assistant", device=dev)
                for j, b in enumerate(dicts(m.get("content"))):
                    if b.get("type") == "tool_use":
                        c.toolcall(self.id, f"{key}:{j}", sid, ts, b.get("name"), device=dev)
                u = sub(m, "metrics")
                inp, cr, cw = (num(u.get(k)) for k in ("inputTokens", "cacheReadTokens", "cacheWriteTokens"))
                if inp or u.get("outputTokens"):
                    c.usage(self.id, key, sid, ts, sub(m, "modelInfo").get("id"), max(0, inp - cr - cw), u.get("outputTokens"), cr, cw,
                            device=dev, ext_cost=u.get("cost"))
            elif own and text and sub(m, "metadata").get("userRunSpan") != 0:       # 0: Cline wrote the message itself
                typed = re.sub(r"<mode_notice>.*?</mode_notice>|</?user_input\b[^>]*>", "", text, flags=re.S).strip()
                c.msg(self.id, key, sid, ts, "user", len(typed), device=dev)


class KiloCode(VSCodeAgentExtension):
    def __init__(self, *a):
        super().__init__(*a)
        self.patterns += ("kilo*.db",)

    def default_roots(self):
        return [Root(paths.dot_local("kilo"), label="kilo"), *super().default_roots()]

    def collect(self, c):
        super().collect(c)
        new = OpenCode()
        new.id = self.id
        for root in self.roots(c.cfg):
            new.files(c, root)
            for f in matches(root.path, "kilo*.db"):
                new.database(c, f, root.device)
            c.flush()


def adapters():
    return [
        Cline("cline", "Cline", "Cline", "saoudrizwan.claude-dev"),
        VSCodeAgentExtension("roo-code", "Roo Code", "Roo", "rooveterinaryinc.roo-cline"),
        KiloCode("kilo-code", "Kilo Code", "Kilo", "kilocode.kilo-code"),
    ]
