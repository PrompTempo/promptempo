"""Apply privacy settings to data already stored. Turning a setting off removes that data now; turning
it back on only affects files read from then on (run `pt collect --rescan` to re-read everything).

What each kind of data is for, how it's kept and whether it can leave this computer: docs/guide/privacy.md."""
from __future__ import annotations

import time

from . import paths
from .config import Config
from .db import file_key, h64

EXPLAIN = {
    "store_titles": "Chat and session titles. Where a tool has none: the first line of the first prompt, up to 60 characters",
    "store_projects": "Project folder names (off: replaced by a stable anonymous id)",
    "store_project_paths": "Full working-directory paths",
    "store_prompt_lengths": "How many characters each prompt had (never the text)",
    "store_tool_names": "Names of the tools agents called (Bash, Edit, ...) and their MCP servers",
    "store_auth_fingerprints": "Which account or API key each session used, as a short one-way hash",
    "keep_names_days": "Forget titles, project names and paths of sessions older than this. Totals stay",
    "offline": "No network at all, which is how it starts. Change it with `pt online` and `pt offline`",
}
# Everything that can use the network once it's allowed. README.md, "What goes online", says the same at more length.
ONLINE = {"by itself, once a day": "download the price list",
          "only when you ask": "sign in, publish, send to your company, look for a newer version (pt update)"}
_ALL = dict.fromkeys((k for k in EXPLAIN if k.startswith("store_")), True)
PRESETS = {         # only "sealed" touches the network setting, and it can only turn it off
    "standard": {**_ALL, "keep_names_days": None},
    "careful": {**_ALL, "store_project_paths": False, "keep_names_days": 30},
    "private": {**_ALL, "store_titles": False, "store_projects": False, "store_project_paths": False, "keep_names_days": None},
    "sealed": {**_ALL, "store_titles": False, "store_projects": False, "store_project_paths": False, "keep_names_days": None, "offline": True},
}


def key_of(name: str | None) -> str | None:
    """'titles' or 'store_titles' -> 'store_titles'"""
    return next((k for k in (name, f"store_{name}") if k in EXPLAIN), None)


def forget_old(con, cfg: Config) -> int:
    """Drop names from sessions past privacy.keep_names_days. Their numbers stay."""
    days = cfg.get("privacy.keep_names_days")
    if not days:
        return 0
    before = time.time() - days * 86400
    n = con.execute("UPDATE sessions SET title=NULL, title_rank=-1, project_path=NULL WHERE last_ts<? AND (title IS NOT NULL OR project_path IS NOT NULL)", (before,)).rowcount
    _hide_projects(con, "last_ts<?", before)
    con.commit()
    return n


def alias(project: str) -> str:
    """The same stand-in for a project's name every time. It's a short hash: somebody who reads the database and guesses the
    name could confirm it."""
    return "project-" + format(h64("project", project) & 0xFFFFFF, "06x")


def _hide_projects(con, where="1", *args) -> int:
    rows = con.execute(f"SELECT DISTINCT project FROM sessions WHERE {where} AND project IS NOT NULL AND project NOT GLOB 'project-" + "[0-9a-f]" * 6 + "'", args).fetchall()
    con.executemany(f"UPDATE sessions SET project=? WHERE {where} AND project=?", [(alias(p), *args, p) for (p,) in rows])
    return len(rows)


def _stay_out(con, cfg: Config) -> int:
    """Without the hashes, every session of a tool is "Not recorded". If an account of that tool was kept out of sharing, or
    out of what a company gets, all of them are from now on: nothing hidden may go out because this was turned off.
    Returns how many tools are kept out of sharing."""
    from . import accounts           # it needs the collectors, and they need this file
    tools: dict[str, list[dict]] = {}
    for row in accounts.overview(con, cfg):
        for tool in row["tools"]:
            tools.setdefault(tool, []).append(row)
    for tool, rows in tools.items():
        change: dict = {}
        if not all(r["share"] for r in rows):
            change["share"] = False
        if not all(r["sync"] for r in rows):
            change["sync"] = None
        accounts.update(cfg, f"none:{tool}", **change)
    cfg.save()
    return sum(not all(r["share"] for r in rows) for rows in tools.values())


def scrub(con, cfg: Config) -> dict:
    """Remove what the settings no longer allow. {what: how many}"""
    done = {}
    if not cfg.privacy("store_titles"):
        done["titles"] = con.execute("UPDATE sessions SET title=NULL, title_rank=-1 WHERE title IS NOT NULL").rowcount
    if not cfg.privacy("store_projects"):
        done["projects"] = _hide_projects(con)
    if not cfg.privacy("store_project_paths"):
        done["paths"] = con.execute("UPDATE sessions SET project_path=NULL WHERE project_path IS NOT NULL").rowcount
    if not cfg.privacy("store_prompt_lengths"):
        done["prompt_lengths"] = con.execute("UPDATE msgs SET chars=NULL WHERE chars IS NOT NULL").rowcount
    if not cfg.privacy("store_tool_names"):
        done["tool_names"] = con.execute("UPDATE toolcalls SET name='(hidden)' WHERE name!='(hidden)'").rowcount
    if not cfg.privacy("store_auth_fingerprints"):
        if con.execute("SELECT EXISTS(SELECT 1 FROM auth) OR EXISTS(SELECT 1 FROM sessions WHERE account IS NOT NULL)").fetchone()[0]:
            done["tools_not_shared"] = _stay_out(con, cfg)
        done["auth"] = con.execute("DELETE FROM auth").rowcount
        con.execute("UPDATE sessions SET account=NULL WHERE account IS NOT NULL")
        paths.auth_log().unlink(missing_ok=True)
        con.execute("DELETE FROM files WHERE file=?", (file_key(paths.auth_log()),))
    done["old_sessions"] = forget_old(con, cfg)
    if any(done.values()):
        con.execute("DELETE FROM meta WHERE k LIKE 'insights:%'")           # worked out from what's gone now, and names some of it
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()       # the write-ahead log still held the old pages
    return done


def rename_computer(con, old: str, new: str) -> None:
    """Give this computer another name, also in what's already stored."""
    for table in ("sessions", "usage", "msgs", "toolcalls", "runs"):
        con.execute(f"UPDATE {table} SET device=? WHERE device=?", (new, old))
    con.commit()
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()


def mark_rescan(con) -> int:
    """Make the next collection re-read every source file from the start (records dedupe by key)."""
    n = con.execute("UPDATE files SET size=-1, offset=0 WHERE missing_since IS NULL").rowcount
    con.commit()
    return n
