"""Cline, Roo Code and Kilo Code (experimental): VS Code extensions that keep one folder per task in
<editor User>/globalStorage/<extension-id>/tasks/<task-id>/ui_messages.json, in any VS Code-based editor.

ui_messages.json is a list of {ts (ms), type: 'say' | 'ask', say / ask, text}:
  say 'task' / 'user_feedback'   a prompt you typed
  say 'api_req_started'          text is JSON {tokensIn, tokensOut, cacheWrites, cacheReads, cost}
  say 'text' / 'completion_result'  a reply
  ask 'tool'                     text is JSON {tool: 'readFile', ...}
The model id isn't in this file, so the tool's own reported cost is used.
"""
from __future__ import annotations

import os

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, dicts, first_line, matches, obj, parsed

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
                c.usage(self.id, key, sid, ts, info.get("model") or f"unknown-{self.id}", info.get("tokensIn"),
                        info.get("tokensOut"), info.get("cacheReads"), info.get("cacheWrites"), 0,
                        device=dev, ext_cost=info.get("cost"))
            elif kind == "tool" and m.get("type") == "ask":
                c.toolcall(self.id, key, sid, ts, (obj(text) or {}).get("tool"), device=dev)


def adapters():
    return [
        VSCodeAgentExtension("cline", "Cline", "Cline", "saoudrizwan.claude-dev"),
        VSCodeAgentExtension("roo-code", "Roo Code", "Roo", "rooveterinaryinc.roo-cline"),
        VSCodeAgentExtension("kilo-code", "Kilo Code", "Kilo", "kilocode.kilo-code"),
    ]
