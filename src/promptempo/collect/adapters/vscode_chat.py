"""VS Code chat sessions (GitHub Copilot Chat and the built-in chat of VS Code-based editors).

<User>/workspaceStorage/<hash>/chatSessions/<id>.json|.jsonl and
<User>/globalStorage/emptyWindowChatSessions/<id>.json|.jsonl. The .jsonl form is a mutation log
(kind 0 = initial state, 1 = set, 2 = append).

Since Copilot bills by usage, a request can carry copilotCredits: what the whole turn cost, 100 to the dollar. That's
counted, as a cost only. The tokens aren't: promptTokens is the turn's last model call alone, and doesn't say how much of it was cached.
"""
from __future__ import annotations

import os

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, full_path, matches, obj, read_small, sub

CREDITS = 100           # to the dollar


def chat_files(user_dir) -> list[str]:
    return matches(user_dir, "workspaceStorage", "*", "chatSessions", "*.json*") + \
        matches(user_dir, "globalStorage", "emptyWindowChatSessions", "*.json*")


def workspace_folder(storage: str) -> str | None:
    """The project folder a workspaceStorage folder is for."""
    return (obj(read_small(os.path.join(storage, "workspace.json"))) or {}).get("folder")


def load_state(path: str, data: bytes) -> dict:
    if not path.endswith(".jsonl"):
        return obj(data) or {}
    state: dict = {}
    for ln in data.splitlines():
        o = obj(ln) or {}
        kind, keys, v = o.get("kind"), o.get("k") or [], o.get("v")
        if kind == 0:
            state = v if isinstance(v, dict) else {}
        elif kind in (1, 2) and keys:
            try:
                tgt = state
                for p in keys[:-1]:
                    tgt = tgt[p]
                if kind == 1:
                    tgt[keys[-1]] = v
                else:
                    arr = tgt.setdefault(keys[-1], []) if isinstance(tgt, dict) else tgt[keys[-1]]
                    arr.extend(v if isinstance(v, list) else [v])
            except (KeyError, IndexError, TypeError, AttributeError):
                break               # what follows builds on a change that can't be made
    return state


def ingest_chat_file(c, tool: str, path: str, dev=None):
    with c.changed_file(path, tool) as data:
        if data is not None:
            _chat(c, tool, path, load_state(path, data), dev)


def _chat(c, tool: str, path: str, state: dict, dev):
    sid = state.get("sessionId") or os.path.basename(path).split(".")[0]
    reqs = dicts(state.get("requests"))
    if not reqs and not state.get("customTitle"):
        return
    folder = workspace_folder(os.path.dirname(os.path.dirname(path)))
    models = sorted({r["modelId"] for r in reqs if isinstance(r.get("modelId"), str)})
    c.sess(tool, sid, ts=any_ts(state.get("creationDate")), project=clean_project(folder), project_path=full_path(folder),
           title=state.get("customTitle"), rank=3, latest=True, meta={"models": models} if models else None, device=dev)
    c.sess(tool, sid, ts=any_ts(state.get("lastMessageDate")), device=dev)
    for i, r in enumerate(reqs):
        ts, rid = any_ts(r.get("timestamp")), r.get("requestId") or f"{sid}:{i}"
        text = str(sub(r, "message").get("text") or "").strip()
        c.sess(tool, sid, ts=ts, title=first_line(text) if i == 0 else None, rank=1, device=dev)
        c.msg(tool, f"{rid}:u", sid, ts, "user", len(text), device=dev)
        if r.get("response"):
            c.msg(tool, f"{rid}:a", sid, ts, "assistant", device=dev)
        credits = r.get("copilotCredits")
        if isinstance(credits, (int, float)) and credits > 0:
            c.usage(tool, rid, sid, ts, "unknown-copilot", ext_cost=credits / CREDITS, device=dev)


class VSCodeCopilot(Adapter):
    id, name, vendor = "vscode-copilot", "VS Code Copilot", "GitHub"
    token_data = False
    patterns = ("workspaceStorage/*/chatSessions/*", "globalStorage/emptyWindowChatSessions/*")

    def default_roots(self):
        return [Root(paths.vscode_user_dir(app), label=app) for app in ("Code", "Code - Insiders", "VSCodium")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in chat_files(str(root.path)):
                ingest_chat_file(c, self.id, f, root.device)
