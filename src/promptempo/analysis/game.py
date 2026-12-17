"""The game layer: levels and ranks from API value, and weekly quests.

Levels run on dollars (what the usage would cost at API list prices), because a token means something
different for every model. Doubling your total is worth three levels.
"""
from __future__ import annotations

import collections
import datetime as dt
import math

BASE = 5.0                  # dollars; sets how fast the first levels go by
RANKS = [(1, "Spark"), (5, "Pilot Light"), (10, "Toaster"), (15, "Space Heater"), (20, "Workstation"), (25, "Server Rack"),
         (30, "Data Center"), (35, "Substation"), (40, "Power Plant"), (45, "National Grid"), (50, "Small Star")]


def cost_at(n: int) -> float:
    """API value needed to reach level n."""
    return BASE * (2 ** ((n - 1) / 3) - 1)


def rank_of(n: int) -> str:
    return [name for at, name in RANKS if n >= at][-1]


def level(cost: float, per_day: float = 0) -> dict:
    """per_day: recent API value per day, to say how far off the next level is."""
    cost = max(0.0, cost or 0)
    n = 1 + int(3 * math.log2(1 + cost / BASE) + 1e-9)
    lo, hi = cost_at(n), cost_at(n + 1)
    after = next(((at, name) for at, name in RANKS if at > n), None)
    return {"n": n, "rank": rank_of(n), "cost": round(cost, 2), "from": round(lo, 2), "next_at": round(hi, 2),
            "progress": round(min(1, max(0, (cost - lo) / (hi - lo))), 3),
            "days_left": math.ceil((hi - cost) / per_day) if per_day > 0 else None,
            "next_rank": {"name": after[1], "level": after[0], "at": round(cost_at(after[0]), 2)} if after else None}


# ---- weekly quests ------------------------------------------------------------------------
# Three a week, the same for everybody. They reward range and efficiency, never spending more.

QUESTS = [
    ("cache", "Warm cache", "Read 95% of input from cache", "database", 0.95, "pct"),
    ("solo", "Let them cook", "One unattended run of an hour", "bike", 1, "h"),
    ("dawn", "Early bird", "10 prompts before 8 am", "sunrise", 10, "n"),
    ("tools", "Second opinion", "Use two different AI tools", "blocks", 2, "n"),
    ("parallel", "Juggler", "Four sessions working at once", "disc-3", 4, "n"),
    ("off", "Touch grass", "One full day without a prompt", "calendar-off", 1, "n"),
    ("models", "Mix and match", "Use three different models", "library", 3, "n"),
    ("thrift", "Bargain hunter", "Pay less per prompt than last week", "badge-dollar-sign", 1, "n"),
    ("projects", "Spread out", "Work in five projects", "folder-plus", 5, "n"),
    ("agents", "Delegate", "Launch 20 subagents", "network", 20, "n"),
    ("focus", "Deep work", "40 prompts in one session", "rabbit", 40, "n"),
    ("brief", "Say less", "Median prompt under 100 characters", "message-square", 1, "n"),
]


def picks(monday: dt.date) -> list[tuple]:
    i = monday.toordinal() // 7 * 3
    return [QUESTS[(i + k) % len(QUESTS)] for k in range(3)]


def quests(con, today: dt.date, activity, launchers: set[str]) -> dict:
    """This week's three quests with progress. activity: insights.activity. launchers: tool calls that start a subagent."""
    monday = today - dt.timedelta(days=today.weekday())
    at = lambda d: dt.datetime.combine(d, dt.time()).timestamp()
    lo, hi, before = at(monday), at(monday + dt.timedelta(days=7)) - 1e-3, at(monday - dt.timedelta(days=7))
    one = lambda sql, *a: con.execute(sql, a).fetchone()
    P = con.execute("SELECT ts, tool, sid, chars FROM msgs WHERE role='user' AND ts BETWEEN ? AND ?", (lo, hi)).fetchall()
    when = [dt.datetime.fromtimestamp(p[0]) for p in P]
    span = "FROM usage WHERE ts BETWEEN ? AND ?"
    inp, cr, cost = one(f"SELECT coalesce(sum(inp+cread+cw5+cw1),0), coalesce(sum(cread),0), coalesce(sum(cost),0) {span}", lo, hi)
    was = one(f"SELECT coalesce(sum(cost),0) {span}", before, lo)[0]
    was_p = one("SELECT count(*) FROM msgs WHERE role='user' AND ts BETWEEN ? AND ?", before, lo)[0]
    _, runs, slots = activity(con, lo, hi)
    chars = sorted(p[3] for p in P if p[3] is not None)
    names = dict(con.execute("SELECT lower(name), count(*) FROM toolcalls WHERE ts BETWEEN ? AND ? GROUP BY 1", (lo, hi)))
    full_days = {monday + dt.timedelta(days=i) for i in range((today - monday).days)}
    value = {
        "cache": cr / inp if inp else 0, "solo": max((r[0] for r in runs), default=0) / 3600, "dawn": sum(5 <= w.hour < 8 for w in when),
        "tools": one("SELECT count(*) FROM (SELECT tool FROM usage WHERE ts BETWEEN ?1 AND ?2 UNION SELECT tool FROM msgs WHERE ts BETWEEN ?1 AND ?2)", lo, hi)[0],
        "parallel": max(slots.values(), default=0), "off": len(full_days - {w.date() for w in when}), "models": one(f"SELECT count(DISTINCT model) {span}", lo, hi)[0],
        "thrift": int(bool(P and was_p and cost > 0 and cost / len(P) < was / was_p)),
        "projects": one("SELECT count(DISTINCT project) FROM sessions WHERE last_ts BETWEEN ? AND ?", lo, hi)[0],
        "agents": sum(v for k, v in names.items() if k in launchers),
        "focus": max(collections.Counter((p[1], p[2]) for p in P).values(), default=0), "brief": int(bool(chars) and chars[len(chars) // 2] < 100),
    }
    return {"ends_in": 7 - today.weekday(), "list": [
        {"id": q, "name": name, "what": what, "icon": icon, "goal": goal, "unit": unit, "value": round(value[q], 3),
         "progress": round(min(1, value[q] / goal), 3), "done": value[q] >= goal} for q, name, what, icon, goal, unit in picks(monday)]}
