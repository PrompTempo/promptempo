"""Which account each session ran on, and which accounts may leave this computer.

An account id is built from what collection recorded, never from a secret or an email address:
  acct:0123456789ab   a claude.ai account; tokens seen with it are folded in
  key:… tok:… bearer:… aws:… gcp:…    an API key, token or cloud profile
                  in all of these, the first 12 characters of a SHA-256 hash (see collect/auth.py)
  dir:codex-work  a second settings folder, such as ~/.codex-work
  cfg:work        the "account" given to a folder in sources.extra_roots
  none:<tool>     nothing recorded
Settings live in config under accounts.<id>: {name, share, sync, plan_usd_month, same_as}. The name is whatever you type and
stays in the settings file on this computer: it's only there so you recognise the account.

`scoped()` is the only way data reaches a profile, a card or a company. It opens the database with the tables replaced
by views that leave out the accounts you didn't allow and estimated usage, and blank what's private: titles, paths, projects, computers,
accounts and MCP server names. So a mistake further on has nothing private to pass along.
"""
from __future__ import annotations

import bisect
import collections
import datetime as dt
import hashlib
import json
import sqlite3
import time

from .collect import tool_names
from .collect.claude_deleted import ESTIMATE
from .config import Config
from .db import h64
from .share.public import model_ids

SAME_PERSON = ("acct:", "tok:", "dir:")         # credentials that stand for a claude.ai account when we know which


def settings(cfg: Config) -> dict:
    return cfg.get("accounts") or {}


def update(cfg: Config, aid: str, **values) -> None:
    """Change an account's settings; None removes one."""
    conf = {k: dict(v) for k, v in (cfg.user.get("accounts") or {}).items()}
    mine = {**conf.get(aid, {}), **values}
    conf[aid] = {k: v for k, v in mine.items() if v is not None}
    if not conf[aid]:
        del conf[aid]
    cfg.set("accounts", conf)


class Resolver:
    def __init__(self, con, cfg: Config):
        self.conf = settings(cfg)
        self.logged = {(t, s): a for t, s, a in con.execute("SELECT tool, sid, account FROM sessions WHERE account IS NOT NULL")}
        rows = con.execute("SELECT tool, sid, src, fp, account, how, first_seen FROM auth ORDER BY first_seen, last_seen").fetchall()
        owner = {}                  # a token seen in one session with a known account belongs to it everywhere
        for tool, sid, _, fp, acct, _, _ in rows:
            acct = acct or self.logged.get((tool, sid))
            if acct and fp.startswith("tok:"):
                owner[fp] = acct
        self.src: dict[str, str] = {}
        self.seen: dict = collections.defaultdict(list)
        self.settled: dict = {}     # the account of each session, once asked for
        guesses: dict = {}
        for tool, sid, src, fp, acct, how, first in rows:
            acct = acct or owner.get(fp) or (self.logged.get((tool, sid)) if fp.startswith(SAME_PERSON) else None)
            aid = f"acct:{acct}" if acct and fp.startswith(SAME_PERSON) else fp
            self.src.setdefault(aid, "claude.ai" if aid.startswith("acct:") else src)
            if how == "folder":
                guesses[(tool, sid)] = aid
            elif not self.seen[(tool, sid)] or self.seen[(tool, sid)][-1][1] != aid:
                self.seen[(tool, sid)].append((first or 0, aid))
        for key, aid in guesses.items():        # where a file was found is the weakest evidence
            if not self.seen.get(key) and key not in self.logged:
                self.seen[key] = [(0, aid)]

    def canon(self, aid: str) -> str:
        for _ in range(8):
            to = (self.conf.get(aid) or {}).get("same_as")
            if not to or to == aid:
                break
            aid = to
        return aid

    def of(self, tool: str, sid: str, ts: float | None = None) -> str:
        """The account a session ran on; with ts, the one signed in at that moment."""
        rows = self.seen.get((tool, sid)) or ()
        if ts is not None and len(rows) > 1:
            return self.canon(rows[max(0, bisect.bisect_right([r[0] for r in rows], ts) - 1)][1])
        if (tool, sid) not in self.settled:
            acct = self.logged.get((tool, sid))
            self.settled[tool, sid] = self.canon(rows[-1][1] if rows else f"acct:{acct}" if acct else f"none:{tool}")
        return self.settled[tool, sid]

    def all_of(self, tool: str, sid: str) -> set[str]:
        return {self.canon(a) for _, a in self.seen.get((tool, sid)) or []} or {self.of(tool, sid)}

    def label(self, aid: str) -> str:
        name = (self.conf.get(aid) or {}).get("name")
        if name:
            return name
        kind, _, rest = aid.partition(":")
        if kind == "none":
            return "Not recorded"
        if kind == "cfg":
            return rest
        return f"{self.src.get(aid, 'claude.ai' if kind == 'acct' else 'Sign-in')} · {rest}"

    def allowed(self, aid: str, purpose: str) -> bool:
        """Accounts are shared unless turned off, and sent to a company only if turned on."""
        return (self.conf.get(aid) or {}).get(purpose, purpose != "sync") is True


def last_30_days() -> tuple[float, float]:
    """Today and the 29 days before it, from midnight, like every other 30-day figure in the app."""
    return dt.datetime.combine(dt.date.today() - dt.timedelta(days=29), dt.time()).timestamp(), time.time() + 86400


def overview(con, cfg: Config, res: Resolver | None = None, span: tuple[float, float] | None = None) -> list[dict]:
    """Every account with its totals, biggest first. cost_30d covers `span` instead, if one is given."""
    res = res or Resolver(con, cfg)
    since, until = span or last_30_days()
    out: dict = {}

    def add(aid, tool, sid, tokens=0, cost=0.0, recent=0.0, last=None):
        a = out.setdefault(aid, {"tools": set(), "sids": set(), "tokens": 0, "cost": 0.0, "cost_30d": 0.0, "last": None})
        a["tools"].add(tool)
        a["sids"].add((tool, sid))
        a["tokens"] += tokens
        a["cost"] += cost
        a["cost_30d"] += recent
        a["last"] = max(a["last"] or 0, last or 0) or None

    for tool, sid, last in con.execute("SELECT tool, sid, last_ts FROM sessions"):
        add(res.of(tool, sid), tool, sid, last=last)
    for tool, sid, tok, cost, recent in con.execute(
            "SELECT tool, sid, sum(inp+out+cread+cw5+cw1), sum(cost), sum(CASE WHEN ts BETWEEN ? AND ? THEN cost ELSE 0 END) FROM usage GROUP BY 1, 2", (since, until)).fetchall():
        if len(res.seen.get((tool, sid)) or []) < 2:
            add(res.of(tool, sid), tool, sid, tok, cost or 0, recent or 0)
        else:
            for ts, t, c in con.execute("SELECT ts, inp+out+cread+cw5+cw1, cost FROM usage WHERE tool=? AND sid=?", (tool, sid)):
                add(res.of(tool, sid, ts), tool, sid, t, c or 0, (c or 0) if ts and since <= ts <= until else 0)
    rows = []
    for aid, a in out.items():
        conf = res.conf.get(aid) or {}
        rows.append({"id": aid, "label": res.label(aid), "named": bool(conf.get("name")), "tools": sorted(a["tools"]), "sessions": len(a["sids"]),
                     "tokens": a["tokens"], "cost": round(a["cost"], 2), "cost_30d": round(a["cost_30d"], 2), "last": a["last"],
                     "plan_usd_month": conf.get("plan_usd_month"), "share": res.allowed(aid, "share"), "sync": res.allowed(aid, "sync")})
    return sorted(rows, key=lambda r: (-r["cost"], -r["sessions"], r["id"]))


def plan(con, cfg: Config, span: tuple[float, float] | None = None, shared=None) -> tuple[float, float] | None:
    """(what the plans cost a month, API value of the accounts they cover), or None if no plan is set. The value is
    for the last 30 days, or for `span`. With a `shared` connection, only accounts that may be shared count."""
    if any(v.get("plan_usd_month") for v in settings(cfg).values()):
        rows = [r for r in overview(con, cfg, span=span) if r["plan_usd_month"] and (shared is None or r["share"])]
        if rows:
            return sum(r["plan_usd_month"] for r in rows), sum(r["cost_30d"] for r in rows)
    total = cfg.get("insights.plan_usd_month")
    if not total:
        return None
    return total, (shared or con).execute("SELECT total(cost) FROM usage WHERE ts BETWEEN ? AND ?", span or last_30_days()).fetchone()[0]


# ---- what may leave this computer ------------------------------------------------------

def scope(con) -> str:
    """'' for the full database, else a digest of what this connection leaves out."""
    try:
        return con.execute("SELECT v FROM temp.pt_scope").fetchone()[0]
    except sqlite3.OperationalError:
        return ""


def scoped(con, cfg: Config, purpose: str = "share"):
    """A connection that only sees what `purpose` ('share' or 'sync') allows. A session that touched a
    hidden account is left out whole, and private values are blanked. For 'share' that goes for models and tools nobody else
    knows too; a company gets those through model_ids() in cloud/client.py."""
    if scope(con):
        return con
    path = con.execute("SELECT file FROM pragma_database_list WHERE name='main'").fetchone()[0]
    res = Resolver(con, cfg)
    sids = con.execute("SELECT tool, sid FROM sessions UNION SELECT tool, sid FROM usage UNION SELECT tool, sid FROM msgs").fetchall()
    hidden = sorted((t, s) for t, s in sids if s.startswith(ESTIMATE) or not all(res.allowed(a, purpose) for a in res.all_of(t, s)))
    share = purpose == "share"
    new = sqlite3.connect(path, timeout=30)
    new.execute("CREATE TEMP TABLE pt_hidden(tool TEXT, sid TEXT, PRIMARY KEY(tool, sid)) WITHOUT ROWID")
    new.executemany("INSERT INTO pt_hidden VALUES (?,?)", hidden)
    swap: dict[str, dict[str, str]] = {t: {} for t in ("sessions", "usage", "msgs", "toolcalls", "auth")}
    if share:
        new.execute("CREATE TEMP TABLE pt_models(model TEXT PRIMARY KEY, label TEXT) WITHOUT ROWID")
        models = [m for (m,) in con.execute("SELECT DISTINCT model FROM usage WHERE model IS NOT NULL")]
        new.executemany("INSERT INTO pt_models VALUES (?,?)", model_ids(models, cfg).items())
        known = ",".join(f"'{t}'" for t in sorted(tool_names()) if t.replace("-", "").isalnum())
        for t in swap.values():
            t.update(tool=f"CASE WHEN x.tool IN ({known}) THEN x.tool ELSE 'other' END")
        swap["usage"]["model"] = "coalesce((SELECT label FROM pt_models p WHERE p.model=x.model), 'Other')"
    for t in ("sessions", "usage", "msgs", "toolcalls"):
        swap[t]["device"] = "'computer'"
    swap["toolcalls"]["name"] = "CASE WHEN x.name LIKE 'mcp%' THEN 'mcp' ELSE x.name END"
    swap["sessions"].update(title="NULL", project_path="NULL", account="NULL", meta="NULL")
    swap["auth"].update(src="''", fp="''", account="NULL")
    new.create_function("pt_anon", 1, lambda p: p and format(h64("project", p) & 0xFFFFFFFF, "x"), deterministic=True)
    swap["sessions"]["project"] = "pt_anon(x.project)"          # they're only counted
    where = " WHERE NOT EXISTS (SELECT 1 FROM pt_hidden n WHERE n.tool=x.tool AND n.sid=x.sid)" if hidden else ""
    for table, exprs in swap.items():
        cols = [r[1] for r in new.execute(f"PRAGMA main.table_info({table})")]
        new.execute(f"CREATE TEMP VIEW {table} AS SELECT " + ", ".join(f"{exprs.get(c, 'x.' + c)} AS {c}" for c in cols) + f" FROM main.{table} x{where}")
    digest = hashlib.sha256(json.dumps([purpose, hidden]).encode()).hexdigest()[:16]
    new.execute("CREATE TEMP TABLE pt_scope(v TEXT)")
    new.execute("INSERT INTO pt_scope VALUES (?)", (digest,))
    new.commit()
    return new
