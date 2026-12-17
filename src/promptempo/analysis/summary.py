"""The tables of the terminal and `pt tui`: usage by month, day or hour, sessions, and one session up close."""
from __future__ import annotations

import datetime as dt

from ..collect import tool_names
from ..text import model_label, plain
from .periods import DAY, local_seconds, midnight, resolve_range, where

PERIODS = {"day": "%Y-%m-%d", "week": "%Y W%W", "month": "%Y-%m", "hour": "%H:00", "weekday": "%w"}
ORDERS = {"cost": "cost DESC, last_active DESC", "recent": "last_active DESC", "prompts": "prompts DESC", "calls": "tool_calls DESC", "length": "hours DESC"}
SESSION = ("tool", "sid", "title", "project", "last_active", "hours", "prompts", "responses", "tool_calls", "cost")


def tools_like(text: str) -> list[str]:
    """Ids of the tools whose id or name holds this text."""
    return [t for t, name in tool_names().items() if text.lower() in f"{t} {name}".lower()]


def _of_tools(tools: list[str] | None) -> tuple[str, list[str]]:
    return ("1", []) if tools is None else (f"tool IN ({','.join('?' * len(tools))})", tools)


def totals(con, start: str, end: str) -> tuple[float, int, int]:
    """(cost, responses, prompts) for local days start..end."""
    w, a = where(start, end)
    cost, n = con.execute(f"SELECT total(cost), count(*) FROM usage WHERE {w}", a).fetchone()
    return cost, n, con.execute(f"SELECT count(*) FROM msgs WHERE role='user' AND {w}", a).fetchone()[0]


def by_period(con, by: str, tools: list[str] | None = None, month: str | None = None, days: int | None = None) -> dict[str, dict]:
    """{label: {cost, n, sess, out, days, prompts, calls, top_model}} for each day, week, month, hour or weekday."""
    lo, hi = con.execute("SELECT min(t), max(t) FROM (SELECT ts t FROM usage UNION ALL SELECT ts FROM msgs UNION ALL SELECT ts FROM toolcalls)").fetchone()
    if lo is None:
        return {}
    rng, args = "ts IS NOT NULL", []
    if month:
        rng, args = where(*resolve_range(month)[:2])
    if days:
        rng, args = f"{rng} AND ts>=?", [*args, midnight(dt.date.today(), 1 - days)]
    of, ids = _of_tools(tools)
    w, args = f"{rng} AND {of}".replace("ts", "+ts"), [*args, *ids]        # rows in the table's own order, so sums are always the same to the last digit
    clock = local_seconds(lo, hi + DAY)
    per, day = (f"strftime('{f}', {clock}, 'unixepoch')" for f in (PERIODS[by], PERIODS["day"]))

    rows: dict = {}
    at = lambda p: rows.setdefault(p, dict(cost=0.0, n=0, sess=0, out=0, days=0, prompts=0, calls=0, top_model=""))
    for p, cost, n, sess, out, active in con.execute(
            f"SELECT {per}, sum(cost), count(*), count(DISTINCT tool||sid), sum(out), count(DISTINCT {day}) FROM usage WHERE {w} GROUP BY 1", args):
        at(p).update(cost=cost or 0.0, n=n, sess=sess, out=out or 0, days=active)
    for p, n in con.execute(f"SELECT {per}, count(*) FROM msgs WHERE {w} AND role='user' GROUP BY 1", args):
        at(p)["prompts"] = n
    for p, n in con.execute(f"SELECT {per}, count(*) FROM toolcalls WHERE {w} GROUP BY 1", args):
        at(p)["calls"] = n
    most: dict = {}
    for p, model, cost in con.execute(f"SELECT {per}, model, sum(cost) FROM usage WHERE {w} GROUP BY 1, 2", args):
        if (cost or 0) > most.get(p, 0):
            most[p], rows[p]["top_model"] = cost, model_label(model)
    return dict(sorted(rows.items()))


def cost_per_day(con, days: int) -> list[float]:
    """What each of the last days cost, oldest first, today included."""
    first = dt.date.today() - dt.timedelta(days=days - 1)
    starts = [midnight(first, n) for n in range(days + 1)]
    return [con.execute("SELECT total(cost) FROM usage WHERE ts>=? AND ts<?", pair).fetchone()[0] for pair in zip(starts, starts[1:])]


def sessions(con, search: str = "", tools: list[str] | None = None, order: str = "cost", limit: int = 300) -> list[dict]:
    w, args = _of_tools(tools)
    if search:
        like = "%" + search.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        w += r" AND (lower(coalesce(title,'')) LIKE ? ESCAPE '\' OR lower(coalesce(project,'')) LIKE ? ESCAPE '\' OR sid LIKE ? ESCAPE '\')"
        args = [*args, like, like, like[1:]]
    return [dict(zip(SESSION, _clean(r))) for r in
            con.execute(f"SELECT {', '.join(SESSION)} FROM session_summary WHERE {w} ORDER BY {ORDERS[order]} LIMIT ?", [*args, limit])]


def _clean(row) -> list:
    """Collecting cleans text now, but older databases can hold titles with control characters in them."""
    return [plain(v) if isinstance(v, str) else v for v in row]


def find_session(con, start: str) -> list[tuple[str, str]]:
    """(tool, id) of the sessions whose id starts like this, most expensive first."""
    return con.execute("SELECT s.tool, s.sid FROM sessions s LEFT JOIN usage u USING (tool, sid) WHERE substr(s.sid, 1, ?)=? GROUP BY 1, 2 ORDER BY total(u.cost) DESC LIMIT 2",
                       (len(start), start)).fetchall()


def session(con, tool: str, sid: str) -> dict | None:
    """Everything about one session, with its models and most used tool calls."""
    me = (tool, sid)
    s = con.execute("SELECT title, project, project_path, datetime(first_ts,'unixepoch','localtime'), datetime(last_ts,'unixepoch','localtime'), (last_ts-first_ts)/3600.0 "
                    "FROM sessions WHERE tool=? AND sid=?", me).fetchone()
    if not s:
        return None
    title, project, path, started, last, hours = _clean(s)
    prompts, replies = con.execute("SELECT count(CASE role WHEN 'user' THEN 1 END), count(CASE role WHEN 'assistant' THEN 1 END) FROM msgs WHERE tool=? AND sid=?", me).fetchone()
    models = con.execute("SELECT model, count(*), sum(inp), sum(out), sum(cread), sum(cw5+cw1), total(cost) FROM usage WHERE tool=? AND sid=? GROUP BY 1 ORDER BY 7 DESC", me).fetchall()
    calls = con.execute("SELECT name, count(*) FROM toolcalls WHERE tool=? AND sid=? GROUP BY 1 ORDER BY 2 DESC", me).fetchall()
    return {"tool": tool, "sid": plain(sid), "title": title or "untitled", "project": project or "—", "path": path, "started": started, "last": last, "hours": hours or 0,
            "prompts": prompts, "replies": replies, "responses": sum(m[1] for m in models), "cost": sum(m[6] for m in models),
            "tool_calls": sum(n for _, n in calls), "models": [(model_label(plain(m)), *rest) for m, *rest in models], "calls": [(plain(name), n) for name, n in calls]}


def runs(con, limit: int) -> list[dict]:
    cur = con.execute("SELECT * FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT ?", (limit,))
    cols = [c[0] for c in cur.description]
    return [{k: v if v is not None or k == "error" else 0 for k, v in zip(cols, r)} for r in cur]


def source_rows(found) -> list[tuple[str, str, dict, str]]:
    """(name, status, folder, notes) for each folder of each tool, with the first two only on its first line."""
    out = []
    for d in found:
        for i, r in enumerate([r for r in d.roots if r["exists"]] or d.roots[:1]):
            notes = [x for x in ("untested on real data" if d.experimental else "", "chats only, no token data" if not d.token_data else "", d.note) if x]
            out.append((d.name, "found" if d.found else "not found", r, ", ".join(notes)) if i == 0 else ("", "", r, ""))
    return out
