"""Totals for a range of days, straight from the database: for the terminal, cards and posters."""
from __future__ import annotations

import collections
import datetime as dt
import hashlib
import json
import time

from ..collect import tool_names
from ..text import model_label

FIRST_DAY = "2000-01-01"        # nothing is older: it stands for "since the beginning"
LOCAL_DAY = "date(ts,'unixepoch','localtime')"
DAY = 86400


def midnight(day: dt.date, after: int = 0) -> float:
    """When a local day starts, in epoch seconds. `after`: days later."""
    return dt.datetime.combine(day + dt.timedelta(days=after), dt.time()).timestamp()


def between(lo: float, hi: float) -> str:
    """SQL for ts in a range. Looking rows up through the index only pays off for a small part of the table."""
    return f"{'ts' if hi - lo < 100 * DAY else '+ts'} BETWEEN ? AND ?"


def streak_runs(days) -> list[tuple[dt.date, int]]:
    """Active days in order, each with how many in a row it makes."""
    out, run, prev = [], 0, None
    for d in sorted(dt.date.fromisoformat(d) for d in set(days)):
        run = run + 1 if prev and (d - prev).days == 1 else 1
        out.append((d, run))
        prev = d
    return out


def resolve_range(rng: str | None = None, start: str | None = None, end: str | None = None, today: dt.date | None = None):
    """'7d' | '30d' | '90d' | 'all' | 'YYYY' | 'YYYY-MM' | explicit start/end -> (start, end, label) as ISO dates."""
    today = today or dt.date.today()
    if start or end:
        s = start or FIRST_DAY
        e = end or today.isoformat()
        return s, e, f"{s} – {e}"
    rng = (rng or "30d").lower()
    if rng == "all":
        return FIRST_DAY, today.isoformat(), "All time"
    if rng.endswith("d") and rng[:-1].isdecimal() and 0 < int(rng[:-1]) < 100_000:
        n = int(rng[:-1])
        return (today - dt.timedelta(days=n - 1)).isoformat(), today.isoformat(), f"Last {n} days"
    if len(rng) == 4 and rng.isdigit():
        return f"{rng}-01-01", min(f"{rng}-12-31", today.isoformat()), rng
    if len(rng) == 7 and rng[4] == "-":
        y, m = int(rng[:4]), int(rng[5:])
        first = dt.date(y, m, 1)
        nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
        return first.isoformat(), (nxt - dt.timedelta(days=1)).isoformat(), first.strftime("%B %Y")
    if rng in ("month", "this-month"):
        return today.replace(day=1).isoformat(), today.isoformat(), today.strftime("%B %Y")
    raise ValueError(f"unknown range: {rng}")


def where(start: str, end: str, tools: list[str] | None = None) -> tuple[str, list]:
    """SQL and its values for rows of local days start..end, in a form that can use the index on ts."""
    w, a = "ts>=? AND ts<?", [midnight(dt.date.fromisoformat(start)), midnight(dt.date.fromisoformat(end), 1)]
    if tools:
        w += f" AND tool IN ({','.join('?' * len(tools))})"
        a += list(tools)
    return w, a


def local_seconds(lo: float, hi: float) -> str:
    """SQL for ts on the local clock, as seconds. SQLite's own 'localtime' gives the same and costs ten times as much
    per row, so the changes of the clock between lo and hi are looked up once here."""
    ahead = lambda t: int(dt.datetime.fromtimestamp(t).astimezone().utcoffset().total_seconds())
    lo, hi = int(lo), int(hi)
    sql, now = "", ahead(lo)
    for t in range(lo, hi, DAY):
        a, b = t, min(t + DAY, hi)
        if ahead(b) != now:
            while b - a > 1:
                mid = (a + b) // 2
                a, b = (mid, b) if ahead(mid) == now else (a, mid)
            sql, now = f"{sql} WHEN ts<{b} THEN {now}", ahead(b)
    return f"(ts+CASE{sql} ELSE {now} END)" if sql else f"(ts+{now})"


def day_of(n: int) -> str:
    """The date of a day counted from 1970."""
    return dt.date.fromordinal(n + 719163).isoformat()


def period(con, start: str, end: str, tools: list[str] | None = None) -> dict:
    """Totals and breakdowns for local days start..end (inclusive)."""
    rng, a = where(start, end, tools)
    first = con.execute("SELECT min(t) FROM (SELECT min(ts) t FROM usage UNION ALL SELECT min(ts) FROM msgs)").fetchone()[0]
    clock = local_seconds(max(a[0], first or a[0]), max(a[0], min(a[1], time.time() + 2 * DAY)))
    day, hour = f"CAST({clock}/{DAY} AS INT)", f"CAST({clock}/3600 AS INT)%24"

    def q(table: str, what: str, groups: str) -> list:
        # The index pays off for a small part of the table. Either way rows come in the table's own order, so sums
        # of fractions end up the same to the last digit.
        part, total = (con.execute(f"SELECT count(*) FROM {table} {w}", x).fetchone()[0] for w, x in (("WHERE ts>=? AND ts<?", a[:2]), ("", ())))
        rows = rng.replace("ts", "+ts") if part * 4 > total else f"h IN (SELECT h FROM {table} WHERE {rng})"
        return con.execute(f"SELECT {what} FROM {table} WHERE {rows} GROUP BY {groups}", a).fetchall()

    by_day: dict = collections.defaultdict(lambda: [0.0, 0, 0])        # cost, responses, prompts
    tokens = [0, 0, 0, 0]
    for d, cost, n, *kinds in q("usage", f"{day}, sum(cost), count(*), sum(inp), sum(out), sum(cread), sum(cw5+cw1)", "1"):
        by_day[day_of(d)][:2] = cost or 0.0, n
        tokens = [t + (k or 0) for t, k in zip(tokens, kinds)]
    by_tool: dict = collections.defaultdict(lambda: [0.0, 0])
    by_model: dict = collections.defaultdict(lambda: [0.0, 0])
    sids = set()
    for tool, model, sid, cost, n in q("usage", "tool, model, sid, sum(cost), count(*)", "1, 2, 3"):
        for sums in (by_tool[tool], by_model[model_label(model)]):
            sums[0] += cost or 0
            sums[1] += n
        sids.add((tool, sid))
    typed, hours, replies, chars = collections.Counter(), [0] * 24, 0, 0
    for tool, sid, d, h, prompts, n, long in q("msgs", f"tool, sid, {day}, {hour}, sum(role='user'), sum(role='assistant'), sum(CASE WHEN role='user' THEN chars END)", "1, 2, 3, 4"):
        by_day[day_of(d)][2] += prompts
        typed[tool] += prompts
        hours[h] += prompts
        replies += n
        chars += long or 0
        sids.add((tool, sid))
    calls = con.execute(f"SELECT name, count(*) FROM toolcalls WHERE {rng} GROUP BY 1 ORDER BY 2 DESC", a).fetchall()

    names = tool_names()
    tool_rows = [{"id": t, "name": names.get(t, t), "cost": round(c, 2), "responses": n} for t, (c, n) in sorted(by_tool.items(), key=lambda kv: (-kv[1][0], kv[0]))]
    tool_rows += [{"id": t, "name": names.get(t, t), "cost": 0.0, "responses": 0} for t in sorted(set(typed) - set(by_tool))]
    for r in tool_rows:
        if r["id"] in typed:
            r["prompts"] = typed[r["id"]]
    active = sorted(d for d, (cost, n, prompts) in by_day.items() if cost > 0.005 or n or prompts)
    days = (dt.date.fromisoformat(end) - dt.date.fromisoformat(max(start, active[0]))).days + 1 if active else 0
    peak = max(sorted(by_day.items()), key=lambda kv: kv[1][0], default=None)
    inp, out, cread, cwrite = tokens
    daily = [[d, round(v[0], 4), v[1], v[2]] for d, v in sorted(by_day.items())]
    return {
        "from": start, "to": end,
        "cost": round(sum(v[0] for v in by_day.values()), 2), "responses": sum(v[1] for v in by_day.values()),
        "prompts": sum(typed.values()), "replies": replies, "prompt_chars": chars,
        "tool_calls": sum(n for _, n in calls), "sessions": len(sids),
        "tokens": {"input": inp, "output": out, "cache_read": cread, "cache_write": cwrite},
        "cache_hit_rate": round(cread / (inp + cread + cwrite), 4) if inp + cread + cwrite else None,
        "active_days": len(active), "days_in_range": max(days, len(active)), "longest_streak": max((n for _, n in streak_runs(active)), default=0),
        "peak_day": {"date": peak[0], "cost": round(peak[1][0], 2)} if peak else None,
        "busiest_hour": hours.index(max(hours)) if any(hours) else None, "prompts_by_hour": hours,
        "tools": tool_rows,
        "models": [{"name": m, "cost": round(c, 2), "responses": n} for m, (c, n) in sorted(by_model.items(), key=lambda kv: -kv[1][0])],
        "top_tool_calls": [{"name": name, "calls": n} for name, n in calls[:5]],
        "daily": daily,                 # [day, cost, responses, prompts]
        "daily_digest": hashlib.sha256(json.dumps(daily, separators=(",", ":")).encode()).hexdigest(),       # stands for the daily series where that isn't included
    }
