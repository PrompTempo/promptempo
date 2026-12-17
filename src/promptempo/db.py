"""SQLite schema. Keeps token counts, timestamps, lengths, names and ids. Of what was written in a chat it keeps at most one
line: a session's title, see collect/util.py first_line().

Every record has a primary key `h`: a 64-bit hash of (tool, source record id), so re-reading a
file never double-counts. Timestamps are epoch seconds (UTC).

The file is on this computer and readable only by you (paths.py). It's as private as your AI tools' own logs, and holds
less. Nothing sends it: what goes out is made from accounts.scoped().
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from pathlib import Path

from . import paths

SCHEMA_VERSION = 1
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);

CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY, started REAL, finished REAL, device TEXT, version TEXT,
  files_seen INT, files_read INT, files_skipped INT, files_missing INT, bytes_read INT,
  new_usage INT, new_msgs INT, new_sessions INT, new_calls INT, new_cost REAL, total_cost REAL, by_tool TEXT, error TEXT);

-- one row per source file promptempo reads; used to skip unchanged files and resume append-only logs.
-- `file` is a hash of the path, because a path names the project. `names` are hashes of the ids in it, to tell which
-- sessions a deleted file held. `head` is a hash of the file's beginning, to notice that it was written anew
CREATE TABLE IF NOT EXISTS files(file INTEGER PRIMARY KEY, names TEXT, tool TEXT, kind TEXT, size INT, mtime REAL,
  offset INT DEFAULT 0, head TEXT, gen INT DEFAULT 0, first_run INT, last_read_run INT, missing_since REAL);

CREATE TABLE IF NOT EXISTS sessions(tool TEXT, sid TEXT, device TEXT, project TEXT, project_path TEXT,
  title TEXT, title_rank INT, first_ts REAL, last_ts REAL, account TEXT, meta TEXT, first_run INT,
  PRIMARY KEY(tool, sid));

-- one row per model response that reported token usage
CREATE TABLE IF NOT EXISTS usage(h INTEGER PRIMARY KEY, tool TEXT, sid TEXT, device TEXT, ts REAL, model TEXT,
  inp INT, out INT, cread INT, cw5 INT, cw1 INT, reasoning INT DEFAULT 0, speed TEXT, ext_cost REAL,
  cost REAL DEFAULT 0, c_in REAL DEFAULT 0, c_out REAL DEFAULT 0, c_cr REAL DEFAULT 0, c_cw REAL DEFAULT 0,
  priced TEXT, first_run INT, last_run INT);

-- typed prompts (role 'user', chars = length) and model replies (role 'assistant'). The times are for streaks, hours and
-- session lengths, chars for how long your prompts are. Never the text
CREATE TABLE IF NOT EXISTS msgs(h INTEGER PRIMARY KEY, tool TEXT, sid TEXT, device TEXT, ts REAL, role TEXT, chars INT, first_run INT);

CREATE TABLE IF NOT EXISTS toolcalls(h INTEGER PRIMARY KEY, tool TEXT, sid TEXT, device TEXT, ts REAL, name TEXT, first_run INT);

-- which account a session ran on. fp and account are hashes, see collect/auth.py
CREATE TABLE IF NOT EXISTS auth(tool TEXT, sid TEXT, src TEXT, fp TEXT, account TEXT, how TEXT,
  first_seen REAL, last_seen REAL, PRIMARY KEY(tool, sid, fp));

CREATE INDEX IF NOT EXISTS usage_ts ON usage(ts);
CREATE INDEX IF NOT EXISTS msgs_ts ON msgs(ts);
"""

# Convenience views for ad-hoc queries (`pt sql`, sqlite3, Datasette). Dates are local time.
VIEWS = {
    "daily": """SELECT date(ts,'unixepoch','localtime') AS day, tool, device, count(*) AS responses, round(sum(cost),4) AS cost,
        sum(inp) AS input_tokens, sum(out) AS output_tokens, sum(cread) AS cache_read_tokens, sum(cw5+cw1) AS cache_write_tokens
        FROM usage GROUP BY 1, 2, 3""",
    "monthly": """SELECT strftime('%Y-%m', ts,'unixepoch','localtime') AS month, tool, count(*) AS responses,
        round(sum(cost),2) AS cost, count(DISTINCT sid) AS sessions, count(DISTINCT date(ts,'unixepoch','localtime')) AS active_days,
        sum(out) AS output_tokens FROM usage GROUP BY 1, 2""",
    "prompts_daily": """SELECT date(ts,'unixepoch','localtime') AS day, tool, sum(role='user') AS prompts,
        sum(role='assistant') AS replies, sum(CASE WHEN role='user' THEN chars END) AS prompt_chars
        FROM msgs WHERE ts IS NOT NULL GROUP BY 1, 2""",
    "by_model": """SELECT tool, model, count(*) AS responses, round(sum(cost),2) AS cost, sum(inp) AS input_tokens,
        sum(out) AS output_tokens, sum(cread) AS cache_read_tokens, sum(cw5+cw1) AS cache_write_tokens, priced AS priced_as
        FROM usage GROUP BY 1, 2 ORDER BY cost DESC""",
    "session_summary": """SELECT s.tool, s.sid, s.device, s.title, s.project, s.project_path,
        datetime(s.first_ts,'unixepoch','localtime') AS started, datetime(s.last_ts,'unixepoch','localtime') AS last_active,
        round((s.last_ts - s.first_ts)/3600.0, 2) AS hours, coalesce(u.responses,0) AS responses, round(coalesce(u.cost,0),2) AS cost,
        coalesce(m.prompts,0) AS prompts, coalesce(m.replies,0) AS replies, coalesce(t.tool_calls,0) AS tool_calls
        FROM sessions s
        LEFT JOIN (SELECT tool, sid, count(*) AS responses, sum(cost) AS cost FROM usage GROUP BY 1, 2) u USING (tool, sid)
        LEFT JOIN (SELECT tool, sid, sum(role='user') AS prompts, sum(role='assistant') AS replies FROM msgs GROUP BY 1, 2) m USING (tool, sid)
        LEFT JOIN (SELECT tool, sid, count(*) AS tool_calls FROM toolcalls GROUP BY 1, 2) t USING (tool, sid)""",
    "tool_calls_daily": """SELECT date(ts,'unixepoch','localtime') AS day, tool, name, count(*) AS calls
        FROM toolcalls WHERE ts IS NOT NULL GROUP BY 1, 2, 3""",
    "run_log": """SELECT id AS run, datetime(started,'unixepoch','localtime') AS started, round(finished-started,1) AS seconds,
        files_seen, files_read, new_usage AS new_responses, new_msgs AS new_messages, new_sessions, round(new_cost,2) AS new_cost,
        round(total_cost,2) AS total_cost FROM runs WHERE finished IS NOT NULL""",
}


def h64(*parts) -> int:
    """Stable signed 64-bit hash, used as a compact primary key."""
    return int.from_bytes(hashlib.blake2b("\0".join(map(str, parts)).encode(errors="surrogatepass"), digest_size=8).digest(), "big", signed=True)


def file_key(path) -> int:
    return h64("file", path)


def name_keys(path) -> list[int]:
    """Hashes of the parts of a path that can be a session's id: the last folders, the file's name, and any UUID in them."""
    parts = re.split(r"[\\/]", str(path))[-6:]
    return sorted({h64("name", n) for p in parts for n in (p, p.split(".")[0], *UUID.findall(p))})


def open_readonly(path: str | Path, theirs: bool = False) -> sqlite3.Connection:
    """A database we only look at. `theirs`: it belongs to another tool, so nothing in it changes, and
    SQLite makes no side files next to it. (Only if that tool stopped halfway and left a -wal file, SQLite needs a -shm file
    to read it.) Waits a moment if it's locked."""
    path = Path(path).absolute()
    mode = "?mode=ro"
    if theirs and not os.path.exists(f"{path}-wal"):
        with open(path, "rb") as f:
            if f.read(20)[18:19] == b"\x02":         # in write-ahead mode with nobody using it: opening it would make them
                mode += "&immutable=1"
    uri = re.sub(r"^file://(?=[^/])", "file:////", path.as_uri())           # a home folder on a server, the way SQLite wants it
    con = sqlite3.connect(uri + mode, uri=True, timeout=5 if theirs else 30)
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA trusted_schema=OFF")       # views in a file from elsewhere can't call functions with side effects
    con.text_factory = lambda b: b.decode("utf-8", "replace")
    return con


def _views(con) -> dict:
    return dict(con.execute("SELECT name, sql FROM sqlite_master WHERE type='view'"))


def _use_wal(con) -> None:
    """Write-ahead mode, so the dashboard can read while a collection writes. The first switch needs the file to itself,
    and SQLite doesn't wait for that by itself."""
    until = time.monotonic() + 30
    while con.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
        try:
            con.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            if time.monotonic() > until:
                raise
            time.sleep(0.05)


def connect(path: Path | None = None, readonly: bool = False) -> sqlite3.Connection:
    path = path or paths.db_path()
    if readonly:
        if not path.exists():
            raise SystemExit("no data yet: run `pt collect` first")
        return open_readonly(path)
    paths.ensure_private_dir(path.parent)
    if not path.exists():
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))         # SQLite gives its side files the same permissions
    con = sqlite3.connect(path, timeout=30)
    _use_wal(con)
    con.execute("PRAGMA secure_delete=ON")      # what a privacy setting removes is overwritten, not just unlinked
    con.executescript(SCHEMA)
    made = meta_get(con, "schema")
    if made and int(made) > SCHEMA_VERSION:
        con.close()
        raise SystemExit("your data was last used by a newer version of Promptempo. Update this one: pt update")
    want = {name: f"CREATE VIEW {name} AS {sql}" for name, sql in VIEWS.items()}
    if not want.items() <= _views(con).items():
        con.execute("BEGIN IMMEDIATE")          # the dashboard opens several at once: only one of them changes the views
        have = _views(con)
        for name, sql in want.items():
            if have.get(name) != sql:
                con.execute(f"DROP VIEW IF EXISTS {name}")
                con.execute(sql)
        con.commit()
    con.execute("INSERT OR IGNORE INTO meta(k, v) VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
    con.commit()
    return con


def meta_get(con, k, default=None):
    row = con.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
    return row[0] if row else default


def meta_set(con, k, v):
    con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES (?, ?)", (k, None if v is None else str(v)))
