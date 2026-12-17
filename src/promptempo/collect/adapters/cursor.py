"""Cursor: <User>/globalStorage/state.vscdb (SQLite, table cursorDiskKV).

composerData:<id>  one chat ("composer") with its bubbles inline (older versions) or
bubbleId:<composer>:<bubble> rows (newer versions). type 1 = user, 2 = AI. Workspace databases
say which project each composer belongs to. Cursor bills by plan, and the local data has no
reliable per-response token counts, so these are chats only.
"""
from __future__ import annotations

import os

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, full_path, matches, obj, sub
from .vscode_chat import chat_files, ingest_chat_file, workspace_folder


class Cursor(Adapter):
    id, name, vendor = "cursor", "Cursor", "Anysphere"
    token_data = False
    patterns = ("globalStorage/state.vscdb", "workspaceStorage/*/state.vscdb")

    def default_roots(self):
        return [Root(paths.vscode_user_dir("Cursor"))]

    def collect(self, c):
        for root in self.roots(c.cfg):
            base, dev = str(root.path), root.device
            for wdb in matches(base, "workspaceStorage", "*", "state.vscdb"):
                self.workspace(c, wdb, dev)
            gdb = os.path.join(base, "globalStorage", "state.vscdb")
            if os.path.exists(gdb):
                self.global_db(c, gdb, dev)
            for f in chat_files(base):
                ingest_chat_file(c, self.id, f, dev)

    def workspace(self, c, wdb, dev):
        """Which project each chat belongs to."""
        with c.changed_db(wdb, self.id) as (con, _):
            folder = workspace_folder(os.path.dirname(wdb))
            for (value,) in con.execute("SELECT value FROM ItemTable WHERE key='composer.composerData'") if con else ():
                for comp in dicts((obj(value) or {}).get("allComposers")):
                    if comp.get("composerId"):
                        c.sess(self.id, comp["composerId"], project=clean_project(folder), project_path=full_path(folder), device=dev)

    def global_db(self, c, gdb, dev):
        with c.changed_db(gdb, self.id) as (con, _):
            for key, value in con.execute("SELECT key, value FROM cursorDiskKV WHERE key LIKE 'composerData:%' OR key LIKE 'bubbleId:%'") if con else ():
                d, parts = obj(value), str(key).split(":")
                if d and parts[0] == "composerData":
                    self.composer(c, d.get("composerId") or parts[1], d, dev)
                elif d and len(parts) >= 3:
                    ts = any_ts(d.get("createdAt"))
                    c.sess(self.id, parts[1], ts=ts, device=dev)
                    self.bubble(c, parts[1], parts[2], d, ts, dev)

    def composer(self, c, cid, d, dev):
        bubbles = dicts(d.get("conversation"))
        if not bubbles and not d.get("name") and not d.get("fullConversationHeadersOnly"):
            return
        created = any_ts(d.get("createdAt"))
        c.sess(self.id, cid, ts=created, title=d.get("name"), rank=3, latest=True, device=dev)
        c.sess(self.id, cid, ts=any_ts(d.get("lastUpdatedAt")), device=dev)
        for b in bubbles:
            if b.get("bubbleId"):
                if b.get("type") == 1 and b.get("text"):
                    c.sess(self.id, cid, title=first_line(str(b["text"])), rank=1, device=dev)
                self.bubble(c, cid, b["bubbleId"], b, any_ts(sub(b, "timingInfo").get("clientStartTime")) or created, dev)

    def bubble(self, c, cid, bid, b, ts, dev):
        user = b.get("type") == 1
        c.msg(self.id, f"{cid}:{bid}", cid, ts, "user" if user else "assistant", len(str(b.get("text") or "")) if user else None, device=dev)
