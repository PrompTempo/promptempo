"""Google Gemini CLI (experimental): ~/.gemini/tmp/<project>/chats/ ($GEMINI_CLI_HOME/.gemini).

Newer versions append to session-*.jsonl (subagents one folder deeper): a metadata line
{sessionId, startTime, summary?}, then one line per message, plus {"$set"}, {"$rewindTo"} and
{"$patch"} edits. A message is appended again with the same id once its tokens arrive. Older versions
write one session-*.json with messages: [...]. A message has id, timestamp, type ('user' | 'gemini' |
...), content, toolCalls[{id, name}], model and tokens {input, output, cached, thoughts, tool, total}.
Input includes cached tokens; thinking is separate from output and billed as output.
Rewound messages still count: they were billed.
"""
from __future__ import annotations

import os
from pathlib import Path

from ... import paths
from ..base import Adapter, Root
from ..util import any_ts, clean_project, dicts, first_line, matches, num, obj, read_small, sub, text_of


INJECTED = ("<session_context>",)       # like tool results, a 'user' message nobody typed


class GeminiCLI(Adapter):
    id, name, vendor = "gemini-cli", "Gemini CLI", "Google"
    experimental = True
    patterns = ("tmp/*/chats/session-*.json", "tmp/*/chats/**/*.jsonl")

    def default_roots(self):
        home = os.environ.get("GEMINI_CLI_HOME")
        return [Root((Path(home).expanduser() if home else paths.HOME) / ".gemini")]

    def collect(self, c):
        for root in self.roots(c.cfg):
            for f in matches(root.path, "tmp", "*", "chats", "session-*.json"):
                if os.path.exists(f + "l"):
                    continue                # resumed in the newer format, which repeats everything
                with c.changed_file(f, self.id) as data:
                    if s := obj(data):
                        ctx = self.start(c, s, f, root)
                        for i, m in enumerate(dicts(s.get("messages"))):
                            self.message(c, m, ctx, i)
                        c.sess(self.id, ctx["sid"], ts=any_ts(s.get("lastUpdated")), device=root.device)
            for f in matches(root.path, "tmp", "*", "chats", "**", "*.jsonl"):
                row = c.con.execute("SELECT sid FROM sessions WHERE tool=? AND meta LIKE ?", (self.id, f'%"file": "{os.path.basename(f)}"%')).fetchone()
                ctx = {"sid": row[0] if row else os.path.basename(f)[:-6], "root": root, "file": f, "device": root.device}
                c.read_lines(f, self.id, lambda b, x: self.line(c, b, x), ctx)
                c.flush()

    def start(self, c, s, path, root):
        sid = s.get("sessionId") or os.path.basename(path).rsplit(".", 1)[0]
        slug = os.path.relpath(path, root.path / "tmp").split(os.sep)[0]
        cwd = read_small(root.path / "tmp" / slug / ".project_root").decode("utf-8", "replace").strip() or None
        is_hash = len(slug) == 64
        c.sess(self.id, sid, ts=any_ts(s.get("startTime")), project=clean_project(cwd) if cwd else f"gemini-cli {slug[:8]}" if is_hash else slug,
               project_path=cwd, title=s.get("summary"), rank=3, latest=True, device=root.device, meta={"file": os.path.basename(path)})
        return {"sid": sid, "root": root, "file": path, "device": root.device}

    def line(self, c, b, ctx):
        d = obj(b)
        if not d:
            return
        if d.get("sessionId") and not d.get("type"):
            ctx.update(self.start(c, d, ctx["file"], ctx["root"]))
        elif "$set" in d:
            c.sess(self.id, ctx["sid"], title=sub(d, "$set").get("summary"), rank=3, latest=True, device=ctx["device"])
        elif d.get("id") and d.get("type"):
            self.message(c, d, ctx)

    def message(self, c, m, ctx, i=0):
        sid, dev, ts, typ = ctx["sid"], ctx["device"], any_ts(m.get("timestamp")), m.get("type")
        mid = m.get("id") or f"{sid}:{i}"
        if typ == "user":
            text = text_of(m.get("content"))
            if not text.lstrip().startswith(INJECTED) and not any("functionResponse" in p for p in dicts(m.get("content"))):
                c.sess(self.id, sid, title=first_line(text), rank=1, device=dev)
                c.msg(self.id, mid, sid, ts, "user", len(text), device=dev)
        elif typ == "gemini":
            c.msg(self.id, mid, sid, ts, "assistant", device=dev)
            tok = sub(m, "tokens")
            n = lambda k: num(tok.get(k))
            if tok:
                c.usage(self.id, mid, sid, ts, m.get("model") or "unknown-gemini", max(0, n("input") - n("cached")) + n("tool"),
                        n("output") + n("thoughts"), n("cached"), 0, 0, reasoning=n("thoughts"), device=dev)
            for j, tc in enumerate(dicts(m.get("toolCalls"))):
                c.toolcall(self.id, tc.get("id") or f"{mid}:{j}", sid, ts, tc.get("name"), device=dev)
        if ts:
            c.sess(self.id, sid, ts=ts, device=dev)
