"""Windsurf (Codeium): ~/.codeium/windsurf/cascade/<id>.pb holds each Cascade conversation, encrypted.
They're counted as sessions (by file time) with no readable content or tokens. The editor's own
chat sessions, if any, use the VS Code format.
"""
from __future__ import annotations

import os

from ... import paths
from ..base import Adapter, Root
from ..util import matches
from .vscode_chat import chat_files, ingest_chat_file


class Windsurf(Adapter):
    id, name, vendor = "windsurf", "Windsurf", "Cognition"
    token_data = False
    patterns = ("cascade/*.pb",)

    def default_roots(self):
        return [Root(paths.HOME / ".codeium" / "windsurf")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for p in matches(root.path, "cascade", "*.pb"):
                ch = c.touch_if_changed(p, self.id)
                if ch:
                    sid = os.path.basename(p)[:-3]
                    c.sess(self.id, sid, ts=ch["mtime"], title=f"Cascade conversation {sid[:8]} (encrypted)", rank=0,
                           meta={"encrypted": True}, device=root.device)
        for f in chat_files(str(paths.vscode_user_dir("Windsurf"))):
            ingest_chat_file(c, self.id, f)
