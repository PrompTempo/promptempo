"""The collector: reads changed source files through the adapters and keeps numbers in SQLite.

Files that haven't changed since the last run are skipped; append-only logs are read from where
the previous run stopped. Records are keyed by hash so re-reading never double-counts, and data
from files a tool later deletes stays in the database.
"""
from __future__ import annotations

import collections
import contextlib
import hashlib
import json
import math
import os
import sqlite3
import stat
import time

from .. import __version__
from ..config import Config
from ..db import file_key, h64, name_keys, open_readonly
from ..privacy import alias
from .util import num, when, word

MAX_LINE, MAX_FILE = 64 << 20, 256 << 20


def _reason(e: Exception) -> str:
    """What went wrong, without anything from the file itself, which an error's own text can repeat."""
    if isinstance(e, OSError):
        return f"{type(e).__name__}: {e.strerror}"          # its own text names the file
    if isinstance(e, sqlite3.Error):
        return f"{type(e).__name__}: {e}"
    at = e.__traceback__
    while at and at.tb_next:
        at = at.tb_next
    return type(e).__name__ + (f" at {os.path.basename(at.tb_frame.f_code.co_filename)}:{at.tb_lineno}" if at else "")


def _dollars(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v < 1e6 else None


class Collector:
    def __init__(self, con: sqlite3.Connection, cfg: Config):
        self.con, self.cfg = con, cfg
        self.device = cfg.device
        self.run = con.execute("INSERT INTO runs(started, device, version) VALUES (?,?,?)",
                               (time.time(), self.device, __version__)).lastrowid
        con.commit()
        self.stats = collections.Counter()
        self.seen: set[int] = set()
        self.read: list[str] = []       # tools read to the end in this run
        self.S: dict = {}
        self.U, self.M, self.T, self.A = [], [], [], []
        self.log: list[str] = []        # for the screen
        self.kept: list[str] = []       # the same without paths, for the database
        self.p_titles = cfg.privacy("store_titles")
        self.p_projects = cfg.privacy("store_projects")
        self.p_paths = cfg.privacy("store_project_paths")
        self.p_lengths = cfg.privacy("store_prompt_lengths")
        self.p_tools = cfg.privacy("store_tool_names")
        self.p_auth = cfg.privacy("store_auth_fingerprints")
        self.adapter = None

    # ---- file change tracking ------------------------------------------------
    def check(self, path, kind: str):
        """Change info if the file is new or changed since it was last read, else None."""
        path = str(path)
        try:
            st = os.stat(path)
        except (OSError, ValueError):
            return None
        if not stat.S_ISREG(st.st_mode):        # a pipe or a device would never end
            return None
        size, mtime = st.st_size, st.st_mtime
        if kind == "sqlite":
            try:
                w = os.stat(path + "-wal")
                size, mtime = size + w.st_size, max(mtime, w.st_mtime)
            except OSError:
                pass
        key = file_key(path)
        self.seen.add(key)
        self.stats["files_seen"] += 1
        row = self.con.execute("SELECT size, mtime, offset, head, gen, missing_since FROM files WHERE file=?", (key,)).fetchone()
        if row and row[0] == size and abs((row[1] or 0) - mtime) < 1e-6:
            if row[5]:                          # it was gone for a while, like on a disk that wasn't there
                self.con.execute("UPDATE files SET missing_since=NULL WHERE file=?", (key,))
            self.stats["files_skipped"] += 1
            return None
        self.stats["files_read"] += 1
        prev = dict(zip(("size", "mtime", "offset", "head", "gen"), row)) if row else None
        return {"size": size, "mtime": mtime, "prev": prev}

    def mark(self, path, tool: str, kind: str, c: dict, offset: int = 0, head: str | None = None, gen: int = 0):
        self.con.execute(
            "INSERT INTO files(file, names, tool, kind, size, mtime, offset, head, gen, first_run, last_read_run, missing_since) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL) ON CONFLICT(file) DO UPDATE SET tool=excluded.tool, size=excluded.size, "
            "mtime=excluded.mtime, offset=excluded.offset, head=excluded.head, gen=excluded.gen, "
            "last_read_run=excluded.last_read_run, missing_since=NULL",
            (file_key(path), json.dumps(name_keys(path)), tool, kind, c["size"], c["mtime"], offset, head, gen, self.run, self.run))

    def unmark(self, path) -> None:
        """Read this file again next time."""
        self.con.execute("DELETE FROM files WHERE file=?", (file_key(path),))

    @contextlib.contextmanager
    def changed_file(self, path, tool: str):
        """The contents of a file that changed, else None. A file that can't be understood is noted and left until it
        changes again, so it doesn't stop the ones after it."""
        c, data = self.check(path, "file"), None
        if c and c["size"] > MAX_FILE:
            self.note(tool, path, "bigger than this reads")
        elif c:
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError as e:
                self.note(tool, path, e)
        if c:
            self.mark(path, tool, "file", c)
        self.stats["bytes_read"] += len(data or b"")
        try:
            yield data
        except sqlite3.Error:           # our own database: that's not the file's fault
            raise
        except Exception as e:
            self.note(tool, path, e)

    def touch_if_changed(self, path, tool: str):
        """Register a file without reading it (e.g. encrypted). Returns change info or None."""
        c = self.check(path, "file")
        if c:
            self.mark(path, tool, "file", c)
        return c

    def read_lines(self, path, tool: str, handler, ctx=None):
        """Incrementally read a line-oriented file (JSONL) from where the last run stopped.
        A rewritten file (first 1 KB changed, or it shrank) is read again from the start."""
        c = self.check(path, "jsonl")
        if not c:
            return
        try:
            f = open(path, "rb")
        except OSError as e:
            self.note(tool, path, e)
            return
        prev, off, gen, bad = c["prev"], 0, 0, collections.Counter()
        with f:
            head = hashlib.sha1(f.read(1024)).hexdigest()
            if prev:
                gen = prev["gen"] or 0
                if prev["offset"] >= 1024 and c["size"] >= prev["offset"] and prev["head"] == head:
                    off = prev["offset"]
                elif prev["offset"]:
                    gen += 1
            f.seek(off)
            pos = off
            while ln := f.readline(MAX_LINE):
                whole = ln.endswith(b"\n")
                if not whole:
                    rest = ln
                    while len(rest) == MAX_LINE and not rest.endswith(b"\n"):
                        rest = f.readline(MAX_LINE)
                    if not rest.endswith(b"\n"):
                        break                           # still being written: read it next time
                pos = f.tell()
                if not whole:
                    bad["too long"] += 1
                elif ln.strip():
                    try:
                        handler(ln, ctx)
                    except sqlite3.Error:
                        raise
                    except Exception as e:              # one broken line must not hide the rest
                        bad[_reason(e)] += 1
                if len(self.U) + len(self.M) + len(self.T) > 50_000:
                    self.flush()
        self.stats["bytes_read"] += pos - off
        for why, n in bad.items():
            self.note(tool, path, f"{n} {'line' if n == 1 else 'lines'} skipped, {why}")
        self.mark(path, tool, "jsonl", c, offset=pos, head=head, gen=gen)

    def note(self, tool: str, path, why) -> None:
        """Show a problem, and remember it for `pt doctor` without the path. Never what the file says."""
        why = _reason(why) if isinstance(why, Exception) else why
        self.log.append(f"{tool}: {path}: {why}")
        self.kept.append(f"{tool}: {why}")

    @contextlib.contextmanager
    def changed_db(self, path, tool: str):
        """(connection, since) for a SQLite source that changed, else (None, 0). Rows older than `since`
        (epoch seconds) were read by an earlier run. A database that can't be read is logged and retried next time."""
        ch = self.check(path, "sqlite")
        if not ch:
            yield None, 0
            return
        prev = ch["prev"]
        try:
            con = open_readonly(path, theirs=True)
        except (OSError, ValueError, sqlite3.Error) as e:
            self.note(tool, path, e)
            yield None, 0
            return
        try:
            yield con, (prev["mtime"] - 3600 if prev and prev["size"] >= 0 else 0)
            self.mark(path, tool, "sqlite", ch)
        except Exception as e:
            self.note(tool, path, e)
        finally:
            con.close()

    # ---- records ---------------------------------------------------------------
    def sess(self, tool, sid, ts=None, project=None, project_path=None, title=None, rank=0, latest=False,
             account=None, meta=None, device=None):
        """A session: what you recognise it by in your own list. Title, project name and folder can each be turned off
        (`pt privacy set titles off`, projects, project_paths), which also removes the ones kept. They can tell a reader of
        this database what you work on, so accounts.scoped() blanks them in everything that goes out."""
        sid, ts = word(sid) or "unknown", when(ts)
        key = (tool, sid)
        s = self.S.get(key)
        root = getattr(self.adapter, "current", None)
        if s is None and root is not None and root.account:
            self.auth(tool, sid, "Folder", root.account[0], root.account[1], "folder")
        if s is None:
            s = self.S[key] = dict(project=None, project_path=None, title=None, rank=-1, latest=False, first=None,
                                   last=None, account=None, meta={}, device=None)
        if ts:
            s["first"] = ts if s["first"] is None else min(s["first"], ts)
            s["last"] = ts if s["last"] is None else max(s["last"], ts)
        project, title = word(project), word(title) if isinstance(title, str) else None
        if project and not s["project"]:
            s["project"] = project if self.p_projects else alias(project)
        if project_path and not s["project_path"] and self.p_paths:
            s["project_path"] = word(project_path, 1000)
        if title and self.p_titles and (rank > s["rank"] or (rank == s["rank"] and (latest or not s["title"]))):
            s["title"], s["rank"], s["latest"] = title, rank, latest
        if account and self.p_auth:
            s["account"] = word(account)
        if meta:
            s["meta"].update(meta)
        if device and not s["device"]:
            s["device"] = device

    def usage(self, tool, key, sid, ts, model, inp=0, out=0, cr=0, cw5=0, cw1=0, reasoning=0, speed=None, device=None,
              ext_cost=None):
        """One model response. ext_cost: the tool's own dollar figure, used only if the model has no price."""
        self.U.append((h64(tool, key), tool, word(sid) or "unknown", device or self.device, when(ts), word(model) or "unknown",
                       num(inp), num(out), num(cr), num(cw5), num(cw1), num(reasoning), word(speed, 20), _dollars(ext_cost), self.run, self.run))

    def cumulative(self, tool, sid, ts, model, inp=0, out=0, cr=0, cw=0, reasoning=0, ext_cost=None, device=None, per_model=False):
        """For tools that only keep a running total per session: record what was added since the last run."""
        self.flush()
        sid, model, ext_cost = word(sid) or "unknown", word(model) or "unknown", _dollars(ext_cost)
        w, a = "tool=? AND sid=?", [tool, sid]
        if per_model:
            w, a = w + " AND model=?", a + [model]
        had = self.con.execute(f"SELECT coalesce(sum(inp),0), coalesce(sum(out),0), coalesce(sum(cread),0), coalesce(sum(cw5+cw1),0), "
                               f"coalesce(sum(reasoning),0), coalesce(sum(ext_cost),0) FROM usage WHERE {w}", a).fetchone()
        now = [num(v) for v in (inp, out, cr, cw, reasoning)]
        new = [max(0, v - h) for v, h in zip(now, had)]
        spent = max(0.0, (ext_cost or 0) - had[5])
        if any(new[:4]) or spent > 1e-9:
            self.usage(tool, f"{sid}:total:{model}:{now}:{ext_cost}", sid, ts, model, new[0], new[1], new[2], new[3], 0,
                       reasoning=new[4], ext_cost=spent if ext_cost else None, device=device)

    def msg(self, tool, key, sid, ts, role, chars=None, device=None):
        """A prompt or a reply: when, and how long. Never the text. Times show when you work, so outside this computer they're
        only added up: per day for a company you joined, per weekday and hour over a year in a profile you publish."""
        if role in ("user", "assistant"):
            self.M.append((h64(tool, key), tool, word(sid) or "unknown", device or self.device, when(ts), role,
                           num(chars) if self.p_lengths and chars is not None else None, self.run))

    def toolcall(self, tool, key, sid, ts, name, device=None):
        """A tool an agent used, by name, never what it was used on. MCP tools carry the name of their server, which can say
        where you work: outside this computer tool calls are only counted. `pt privacy set tool_names off` keeps just the count."""
        if name := word(name, 120):
            self.T.append((h64(tool, key), tool, word(sid) or "unknown", device or self.device, when(ts), name if self.p_tools else "(hidden)", self.run))

    def auth(self, tool, sid, src, fp, account, how, ts=None):
        if self.p_auth:
            ts = when(ts) or time.time()
            self.A.append((tool, word(sid), word(src), word(fp), word(account), word(how), ts, ts))

    def flush(self):
        con = self.con
        if self.U:
            con.executemany(
                "INSERT INTO usage(h, tool, sid, device, ts, model, inp, out, cread, cw5, cw1, reasoning, speed, ext_cost, first_run, last_run) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(h) DO UPDATE SET inp=excluded.inp, out=excluded.out, "
                "cread=excluded.cread, cw5=excluded.cw5, cw1=excluded.cw1, reasoning=excluded.reasoning, speed=excluded.speed, "
                "ext_cost=excluded.ext_cost, "
                "model=excluded.model, ts=coalesce(usage.ts, excluded.ts), last_run=excluded.last_run "
                # a message can be logged several times while it streams; keep the most complete usage
                "WHERE excluded.inp+excluded.out+excluded.cread+excluded.cw5+excluded.cw1 > usage.inp+usage.out+usage.cread+usage.cw5+usage.cw1",
                self.U)
            self.U = []
        if self.M:
            con.executemany(
                "INSERT INTO msgs(h, tool, sid, device, ts, role, chars, first_run) VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(h) DO UPDATE SET ts=coalesce(excluded.ts, msgs.ts), role=excluded.role, "
                "chars=coalesce(excluded.chars, msgs.chars)", self.M)
            self.M = []
        if self.T:
            con.executemany("INSERT OR IGNORE INTO toolcalls(h, tool, sid, device, ts, name, first_run) VALUES (?,?,?,?,?,?,?)", self.T)
            self.T = []
        if self.A:
            con.executemany(
                "INSERT INTO auth(tool, sid, src, fp, account, how, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(tool, sid, fp) DO UPDATE SET last_seen=max(auth.last_seen, excluded.last_seen), "
                "account=coalesce(excluded.account, auth.account)", self.A)
            self.A = []
        for (tool, sid), s in self.S.items():
            row = con.execute("SELECT device, project, project_path, title, title_rank, first_ts, last_ts, account, meta, first_run "
                              "FROM sessions WHERE tool=? AND sid=?", (tool, sid)).fetchone()
            if row:
                device, project, ppath, title, rank, first, last, account, meta, first_run = row
                meta = json.loads(meta or "{}")
                if s["title"] and (s["rank"] > (rank if rank is not None else -1) or
                                   (s["rank"] == rank and (s["latest"] or not title))):
                    title, rank = s["title"], s["rank"]
                project = project or s["project"]
                ppath = ppath or s["project_path"]
                firsts = [x for x in (first, s["first"]) if x is not None]
                lasts = [x for x in (last, s["last"]) if x is not None]
                first, last = (min(firsts) if firsts else None), (max(lasts) if lasts else None)
                account = s["account"] or account
                device = device or s["device"]
                meta.update(s["meta"])
            else:
                device, project, ppath, title, rank = s["device"], s["project"], s["project_path"], s["title"], s["rank"]
                first, last, account, meta, first_run = s["first"], s["last"], s["account"], s["meta"], self.run
            con.execute("INSERT OR REPLACE INTO sessions(tool, sid, device, project, project_path, title, title_rank, first_ts, "
                        "last_ts, account, meta, first_run) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        (tool, sid, device or self.device, project, ppath, title, rank, first, last, account,
                         json.dumps(meta) if meta else None, first_run))
        self.S = {}
        con.commit()

    # ---- run -------------------------------------------------------------------
    def collect(self, adapters, only: set[str] | None = None, progress=None):
        disabled = set(self.cfg.get("sources.disabled", []) or [])
        for a in adapters:
            if a.id in disabled or (only and a.id not in only):
                continue
            if progress:
                progress(a)
            self.adapter = a
            try:
                a.collect(self)
                self.flush()
                self.read.append(a.id)
            except Exception as e:      # one broken source must not stop the others
                self.log.append(f"{a.id}: {_reason(e)}")
                self.kept.append(self.log[-1])
                self.con.rollback()
                self.S, self.U, self.M, self.T, self.A = {}, [], [], [], []
        now, missing = time.time(), 0
        for key, tool in self.con.execute("SELECT file, tool FROM files WHERE missing_since IS NULL").fetchall():
            if key not in self.seen and tool in self.read:
                self.con.execute("UPDATE files SET missing_since=? WHERE file=?", (now, key))
                missing += 1
        self.stats["files_missing"] = missing
        self.con.commit()

    def finish(self, unpriced=None) -> dict:
        run, q = self.run, (lambda sql, *a: self.con.execute(sql, a).fetchone())
        total = q("SELECT coalesce(sum(cost),0) FROM usage")[0]
        new_usage, new_cost = q("SELECT count(*), coalesce(sum(cost),0) FROM usage WHERE first_run=?", run)
        new_msgs = q("SELECT count(*) FROM msgs WHERE first_run=?", run)[0]
        new_calls = q("SELECT count(*) FROM toolcalls WHERE first_run=?", run)[0]
        new_sessions = q("SELECT count(*) FROM sessions WHERE first_run=?", run)[0]
        by_tool: dict = {}
        for tool, cost, n, nc, nn in self.con.execute(
                "SELECT tool, sum(cost), count(*), sum(CASE WHEN first_run=? THEN cost ELSE 0 END), "
                "sum(CASE WHEN first_run=? THEN 1 ELSE 0 END) FROM usage GROUP BY tool", (run, run)):
            by_tool[tool] = dict(cost=round(cost or 0, 4), n=n, new_cost=round(nc or 0, 4), new_n=nn)
        for tool, nm in self.con.execute("SELECT tool, count(*) FROM msgs WHERE first_run=? GROUP BY tool", (run,)):
            by_tool.setdefault(tool, dict(cost=0, n=0, new_cost=0, new_n=0))["new_msgs"] = nm
        s = self.stats
        err = "\n".join(self.log) or None
        self.con.execute(
            "UPDATE runs SET finished=?, files_seen=?, files_read=?, files_skipped=?, files_missing=?, bytes_read=?, new_usage=?, "
            "new_msgs=?, new_sessions=?, new_calls=?, new_cost=?, total_cost=?, by_tool=?, error=? WHERE id=?",
            (time.time(), s["files_seen"], s["files_read"], s["files_skipped"], s["files_missing"], s["bytes_read"], new_usage,
             new_msgs, new_sessions, new_calls, new_cost, total, json.dumps(by_tool), "\n".join(self.kept) or None, run))
        self.con.commit()
        return dict(run=run, files_seen=s["files_seen"], files_read=s["files_read"], files_skipped=s["files_skipped"],
                    files_missing=s["files_missing"], bytes_read=s["bytes_read"], new_usage=new_usage, new_msgs=new_msgs,
                    new_calls=new_calls, new_sessions=new_sessions, new_cost=new_cost, total_cost=total, by_tool=by_tool,
                    error=err, unpriced=dict(unpriced or {}))
