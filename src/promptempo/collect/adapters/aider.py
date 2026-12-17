"""Aider (experimental): .aider.chat.history.md in each project, plus $AIDER_ANALYTICS_LOG if set.

Aider has no central store, so this looks in the home folder and in every project folder another tool
has already used here. The history is Markdown: '# aider chat started at ...' opens a run (the only
timestamp), '#### ' lines are prompts, and '> Tokens: 12k sent, 450 received. Cost: $0.01 message' is
usage, rounded by Aider. Other places can be added with sources.extra_roots.aider.
"""
from __future__ import annotations

import datetime as dt
import re
import sqlite3

from ... import paths
from ...db import connect, h64
from ..base import Adapter, Root
from ..util import bare_model, clean_project, first_line, in_home

START = re.compile(r"^# aider chat started at (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")
TOKENS = re.compile(r"^> Tokens: ([\d.,]+[kKmM]?) sent(?:, ([\d.,]+[kKmM]?) cache write)?(?:, ([\d.,]+[kKmM]?) cache hit)?, ([\d.,]+[kKmM]?) received")
COST = re.compile(r"Cost: \$([\d.,]+) message")
MODEL = re.compile(r"^> (?:Main model|Model): (\S+)")
HISTORY = ".aider.chat.history.md"


def count(s: str | None) -> int:
    if not s:
        return 0
    mult = {"k": 1e3, "m": 1e6}.get(s[-1].lower(), 1)
    try:
        return int(float(s.rstrip("kKmM").replace(",", "")) * mult)
    except ValueError:              # "1.2.3"
        return 0


def dollars(s: str) -> float | None:
    try:
        return float(s.replace(",", "").rstrip("."))
    except ValueError:
        return None


class Aider(Adapter):
    id, name, vendor = "aider", "Aider", "Aider"
    experimental = True
    patterns = (HISTORY,)

    def default_roots(self):
        out, seen = [Root(paths.HOME)], {str(paths.HOME)}
        try:
            con = connect(readonly=True)
        except (SystemExit, sqlite3.Error):
            return out
        try:
            for (p,) in con.execute("SELECT DISTINCT project_path FROM sessions WHERE project_path IS NOT NULL"):
                if p not in seen and in_home(p):
                    seen.add(p)
                    r = Root(paths.Path(p), label="project")
                    if (r.path / HISTORY).exists():
                        out.append(r)
        except sqlite3.Error:
            pass
        finally:
            con.close()
        return out

    def collect(self, c):
        for root in self.roots(c.cfg):
            f = root.path / HISTORY
            if f.exists():
                with c.changed_file(f, self.id) as data:
                    self.history(c, (data or b"").decode("utf-8", "replace"), str(root.path), root.device)
                c.flush()

    def history(self, c, text, cwd, dev):
        sid = ts = model = None
        prompt, n, pending = [], 0, None

        def end_prompt():
            nonlocal prompt, n
            if prompt and sid:
                body = "\n".join(prompt)
                c.sess(self.id, sid, title=first_line(body), rank=1, device=dev)
                c.msg(self.id, f"{sid}:u:{n}", sid, ts + n, "user", len(body), device=dev)
                n += 1
            prompt = []

        def end_usage(cost=None):
            nonlocal pending, n
            if pending:
                sent, write, hit, got = pending
                c.usage(self.id, f"{sid}:t:{n}", sid, ts + n, bare_model(model) or "unknown-aider", max(0, sent - write - hit), got, hit, write,
                        ext_cost=cost, device=dev)
                c.msg(self.id, f"{sid}:a:{n}", sid, ts + n, "assistant", device=dev)
                n += 1
            pending = None

        for ln in text.splitlines():
            if m := START.match(ln):
                end_prompt()
                end_usage()
                ts = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp()
                sid, n = format(h64("aider", cwd, m.group(1)) & ((1 << 63) - 1), "x"), 0
                c.sess(self.id, sid, ts=ts, project=clean_project(cwd), project_path=cwd, device=dev)
                continue
            if not sid:
                continue
            if ln.startswith("#### "):
                prompt.append(ln[5:])
                continue
            end_prompt()
            if m := MODEL.match(ln):
                model = m.group(1)
            elif m := TOKENS.match(ln):
                end_usage()
                pending = tuple(count(g) for g in m.groups())
            if pending and (m := COST.search(ln)):
                end_usage(dollars(m.group(1)))
        end_prompt()
        end_usage()
