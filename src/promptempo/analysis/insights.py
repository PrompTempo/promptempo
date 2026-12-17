"""What makes the numbers worth showing someone: vibe type, level, streaks, records and achievements.

Everything is computed from counts and timestamps already in the local database. The vibe type, traits
and records follow the period asked for; level, streaks and achievements are always lifetime.
"""
from __future__ import annotations

import bisect
import collections
import datetime as dt
import json
import sqlite3
import statistics

from .. import __version__, accounts, db, icons
from . import game, personas
from ..collect import tool_names
from ..config import Config
from ..text import model_label
from .periods import FIRST_DAY, LOCAL_DAY, between, midnight, streak_runs

IDLE = 600                  # seconds without a response that end a stretch of work
SHAPE = 2                   # raise when compute() returns something new, so saved results are redone
PERIOD = ("period", "persona", "traits", "records", "equivalents")          # the part of compute() that depends on the dates
MIN_PROMPTS = 20            # fewer prompts than this and a vibe type would be noise
SHELL = {"bash", "shell", "run_command", "run_shell_command", "exec_command", "run_terminal_cmd", "execute_command",
         "execute", "local_shell", "terminal", "run_in_terminal", "developer__shell"}
EDITS = {"edit", "write", "multiedit", "notebookedit", "apply_patch", "applypatch", "write_file", "edit_file", "create_file", "delete_file",
         "replace", "write_to_file", "replace_in_file", "replace_file_content", "multi_replace_file_content", "str_replace", "str_replace_editor",
         "str_replace_based_edit_tool", "insert_edit_into_file", "replace_string_in_file", "search_replace", "edit_notebook",
         "developer__text_editor"}              # tool calls that change a file
SUBAGENT = {"agent", "task", "spawn_agent", "new_task", "subagent", "delegate", "dispatch_agent", "runsubagent"}

TIERS = ["Bronze", "Silver", "Gold", "Platinum"]
# id, name, what it counts, unit, thresholds
FAMILIES = [
    ("tokens", "Token Furnace", "tokens processed", "n", (1e8, 1e9, 1e10, 1e11)),
    ("output", "Ghostwriter", "tokens written by models", "n", (1e6, 1e7, 1e8, 1e9)),
    ("cost", "Big Tab", "of usage at API prices", "$", (100, 1_000, 10_000, 100_000)),
    ("streak", "On a Roll", "days in a row", "n", (3, 14, 50, 200)),
    ("days", "Regular", "active days", "n", (7, 30, 120, 365)),
    ("prompts", "Talkative", "prompts typed", "n", (100, 1_000, 10_000, 100_000)),
    ("bigday", "Blackout Day", "prompts in one day", "n", (50, 100, 250, 500)),
    ("deep", "Rabbit Hole", "prompts in one session", "n", (25, 100, 250, 500)),
    ("calls", "Hands-Free", "tool calls by agents", "n", (1_000, 10_000, 100_000, 1_000_000)),
    ("shell", "Shell Shocked", "shell commands run by agents", "n", (500, 5_000, 50_000, 500_000)),
    ("agents", "Middle Manager", "subagents launched", "n", (10, 100, 1_000, 10_000)),
    ("solo", "Look, No Hands", "longest unattended run", "h", (0.5, 1, 3, 8)),
    ("parallel", "Plate Spinner", "sessions working at once", "n", (2, 4, 8, 16)),
    ("tools", "Tool Hopper", "AI tools used", "n", (2, 4, 6, 10)),
    ("models", "Model Collector", "models used", "n", (3, 8, 16, 32)),
    ("projects", "Serial Starter", "projects touched", "n", (3, 10, 30, 100)),
    ("night", "Nocturnal", "prompts between midnight and 5 am", "n", (10, 100, 1_000, 10_000)),
    ("dawn", "Dawn Patrol", "prompts between 5 and 8 am", "n", (10, 100, 1_000, 10_000)),
    ("weekend", "No Days Off", "weekend prompts", "n", (25, 250, 2_500, 25_000)),
]


# ---- helpers -----------------------------------------------------------------------

def streaks(days, today: dt.date) -> dict:
    """days: active ISO dates. The current streak survives until a whole day is missed."""
    runs = streak_runs(days)
    last, run = runs[-1] if runs else (None, 0)
    end, longest = max(runs, key=lambda r: r[1], default=(None, 0))
    return {"current": run if last and (today - last).days <= 1 else 0, "longest": longest, "longest_end": end.isoformat() if end else None,
            "active_today": last == today}


def digits(values, top: int = 9) -> str:
    """Amounts as one digit each, 0 for nothing and `top` for the largest."""
    values = list(values)
    most = max(values, default=0)
    return "".join("0" if not v else str(max(1, round(v / most * top))) for v in values)


def _running(pairs, how="sum"):
    """[(day, value)] -> [(day, total so far)] (how='sum') or best so far ('max')."""
    out, acc = [], 0
    for d, v in sorted(pairs):
        acc = acc + v if how == "sum" else max(acc, v)
        out.append((d, acc))
    return out


def _first_seen(rows):
    """[(thing, first ts)] -> running count of distinct things by day."""
    return _running(collections.Counter(_day(ts) for _, ts in rows if ts).items())


def _day(ts) -> str:
    return dt.date.fromtimestamp(ts).isoformat()


def activity(con, lo: float = 0, hi: float = 1e12) -> tuple[float, list[tuple], dict[int, int]]:
    """Walk every response once. Returns the seconds agents worked, every stretch they kept going with no prompt from
    you as (seconds, start, tool, sid), and how many sessions were working in each five minutes. A gap over IDLE or a
    prompt ends a stretch."""
    prompts = collections.defaultdict(list)
    for tool, sid, ts in con.execute(f"SELECT tool, sid, ts FROM msgs WHERE role='user' AND {between(lo, hi)} ORDER BY ts", (lo, hi)):
        prompts[(tool, sid)].append(ts)
    busy, runs, slots = 0.0, [], collections.defaultdict(set)
    key, start, prev, typed, at = None, 0.0, 0.0, [], 0

    def close():
        if prev > start:
            runs.append((prev - start, start, *key))

    for tool, sid, ts in con.execute(f"SELECT tool, sid, ts FROM usage WHERE {between(lo, hi)} ORDER BY tool, sid, ts", (lo, hi)):
        if (tool, sid) != key:
            close()
            key, start, prev = (tool, sid), ts, ts
            typed = prompts.get(key, [])
            at = bisect.bisect_right(typed, ts)
        slots[int(ts // 300)].add(key)
        interrupted = at < len(typed) and typed[at] <= ts
        if interrupted:
            at = bisect.bisect_right(typed, ts)
        if ts - prev <= IDLE:
            busy += ts - prev
        if interrupted or ts - prev > IDLE:
            close()
            start = ts
        prev = ts
    close()
    return busy, runs, {k: len(v) for k, v in slots.items()}


# ---- the main entry -------------------------------------------------------------------

def compute(con, cfg: Config, start: str = FIRST_DAY, end: str | None = None, today: dt.date | None = None, lifetime: dict | None = None) -> dict:
    """Everything about a period, then what covers all time. Pass that second part as `lifetime` if it's known already."""
    today = today or dt.date.today()
    end = end or today.isoformat()
    covers_all = start <= FIRST_DAY and end >= today.isoformat()
    lo, hi = midnight(dt.date.fromisoformat(start)), midnight(dt.date.fromisoformat(end), 1) - 1e-3
    q = lambda sql, *a: con.execute(sql, a).fetchall()

    # -- prompts in the period
    P = q(f"SELECT tool, sid, ts, chars FROM msgs WHERE role='user' AND {between(lo, hi)} ORDER BY ts", lo, hi)
    when = [dt.datetime.fromtimestamp(p[2]) for p in P]
    n = len(P)
    hours, grid = [0] * 24, [[0] * 24 for _ in range(7)]
    for w in when:
        hours[w.hour] += 1
        grid[w.weekday()][w.hour] += 1
    lengths = [p[3] for p in P if p[3] is not None]
    per_session = collections.Counter((p[0], p[1]) for p in P)
    names = collections.Counter()
    for nm, k in q(f"SELECT name, count(*) FROM toolcalls WHERE {between(lo, hi)} GROUP BY 1", lo, hi):
        names[nm] += k
    calls = sum(names.values())
    tok = q("SELECT coalesce(sum(inp),0), coalesce(sum(out),0), coalesce(sum(cread),0), coalesce(sum(cw5+cw1),0), "
            f"coalesce(sum(cost),0), count(*) FROM usage WHERE {between(lo, hi)}", lo, hi)[0]
    inp, out, cread, cwrite, cost, responses = tok
    tokens = inp + out + cread + cwrite

    persona = None
    if n >= MIN_PROMPTS:
        persona = personas.classify({
            "clock": sum(hours[h] for h in personas.NIGHT_HOURS) / n,
            "voice": statistics.median(lengths) if lengths else None,
            "leash": calls / n,
            "pace": sum(v for v in per_session.values() if v >= personas.LONG_SESSION) / n,
        })

    busy, runs, slots = walked = activity(con, lo, hi)
    longest = max(runs, default=(0, None, None, None))
    by_day = dict(q(f"SELECT {LOCAL_DAY}, sum(inp+out+cread+cw5+cw1) FROM usage WHERE {between(lo, hi)} GROUP BY 1", lo, hi))
    prompt_days = collections.Counter(w.date().isoformat() for w in when)
    top_day = max(by_day.items(), key=lambda kv: kv[1], default=(None, 0))
    top_prompt_day = max(prompt_days.items(), key=lambda kv: kv[1], default=(None, 0))
    words = out * 0.75

    period = {
        "from": start, "to": end, "prompts": n, "sessions": len(per_session), "tool_calls": calls, "responses": responses,
        "tokens": tokens, "output": out, "cost": round(cost, 2),
        "active_days": len(set(by_day) | set(prompt_days)),
        "hours": hours, "grid": grid, "median_prompt": statistics.median(lengths) if lengths else None,
        "cache_hit_rate": round(cread / (inp + cread + cwrite), 4) if inp + cread + cwrite else None,
        "agent_hours": round(busy / 3600, 1),
    }
    return {
        "period": period,
        "persona": persona,
        "traits": _traits(con, lo, hi, period, names, cost, when),
        "records": [r for r in (
            {"id": "tokens_day", "label": "Biggest day", "value": top_day[1], "unit": "tokens", "on": top_day[0]},
            {"id": "prompts_day", "label": "Most prompts in a day", "value": top_prompt_day[1], "unit": "prompts", "on": top_prompt_day[0]},
            {"id": "solo", "label": "Longest unattended run", "value": round(longest[0] / 3600, 2), "unit": "hours",
             "on": _day(longest[1]) if longest[1] else None},
            {"id": "parallel", "label": "Most sessions at once", "value": max(slots.values(), default=0), "unit": "sessions",
             "on": _day(max(slots, key=slots.get) * 300) if slots else None},
        ) if r["value"]],
        "equivalents": {"words": int(words), "novels": round(words / 90_000, 1), "reading_days": round(words / 238 / 60 / 24, 1),
                        "typed_pages": round(sum(lengths) / 1_800, 1)},
        **(lifetime or _lifetime(con, cfg, today, walked if covers_all else None)),
    }


def cached(con, cfg: Config, start: str = FIRST_DAY, end: str | None = None) -> dict:
    """compute(), remembered until the next collection, price change or midnight."""
    today = dt.date.today()
    end = end or today.isoformat()
    run, cost = con.execute("SELECT (SELECT max(id) FROM runs), (SELECT round(total(cost), 2) FROM usage)").fetchone()
    scope = accounts.scope(con)
    group = "insights-shared" if scope else "insights"
    key = json.dumps([__version__, SHAPE, run, cost, today.isoformat(), cfg.get("insights.plan_usd_month"), accounts.settings(cfg), scope])
    slot = f"{group}:{start}:{end}"
    hit = db.meta_get(con, slot)
    if hit:
        hit = json.loads(hit)
        if hit["key"] == key:
            return hit["value"]
    lifetime = None
    if start > FIRST_DAY:
        whole = cached(con, cfg)
        lifetime = {k: v for k, v in whole.items() if k not in PERIOD}
    value = compute(con, cfg, start, end, today, lifetime)
    try:
        head = f'{{"key": {json.dumps(key)}'
        con.execute("DELETE FROM meta WHERE k LIKE ? AND substr(v, 1, ?)<>?", (f"{group}:%", len(head), head))
        db.meta_set(con, slot, json.dumps({"key": key, "value": value}))
        con.commit()
    except sqlite3.OperationalError:        # another process is writing: just don't cache
        con.rollback()
    return value


def _traits(con, lo, hi, p, names, cost, when) -> list[dict]:
    """Short true statements, strongest first. Each carries the number it rests on."""
    out = []
    if cost > 1:
        by = collections.Counter()
        for m, c in con.execute(f"SELECT model, sum(cost) FROM usage WHERE {between(lo, hi)} GROUP BY 1", (lo, hi)):
            by[model_label(m)] += c or 0
        m, c = by.most_common(1)[0]
        if c / cost >= 0.6:
            out.append({"id": "model", "name": f"{m} loyalist", "detail": f"{c / cost:.0%} of spend on one model", "score": c / cost})
    calls = p["tool_calls"]
    if calls >= 100:
        sh = sum(k for nm, k in names.items() if nm.lower() in SHELL) / calls
        if sh >= 0.5:
            out.append({"id": "shell", "name": "Lives in the shell", "detail": f"{sh:.0%} of tool calls are commands", "score": sh})
    if p["prompts"] >= MIN_PROMPTS:
        we = sum(w.weekday() >= 5 for w in when) / p["prompts"]
        if we >= 0.35:
            out.append({"id": "weekend", "name": "Weekend warrior", "detail": f"{we:.0%} of prompts on weekends", "score": we})
        elif we <= 0.08:
            out.append({"id": "weekday", "name": "Keeps weekends free", "detail": f"only {we:.0%} of prompts on weekends", "score": 1 - we})
        h = p["hours"].index(max(p["hours"]))
        out.append({"id": "peak", "name": f"Peaks at {h % 12 or 12} {'am' if h < 12 else 'pm'}",
                    "detail": f"{p['hours'][h] / p['prompts']:.0%} of prompts in that hour", "score": 0.4})
    if p["cache_hit_rate"] and p["cache_hit_rate"] >= 0.9 and p["tokens"] > 1e7:
        out.append({"id": "cache", "name": "Cache whisperer", "detail": f"{p['cache_hit_rate']:.1%} of input from cache", "score": p["cache_hit_rate"] - 0.2})
    return sorted(out, key=lambda t: -t["score"])


def _lifetime(con, cfg: Config, today: dt.date, walked=None) -> dict:
    q = lambda sql, *a: con.execute(sql, a).fetchall()
    usage = q(f"SELECT {LOCAL_DAY}, sum(inp+out+cread+cw5+cw1), sum(out), sum(cost) FROM usage WHERE ts IS NOT NULL GROUP BY 1 ORDER BY 1")
    P = q("SELECT ts, tool, sid FROM msgs WHERE role='user' AND ts IS NOT NULL ORDER BY ts")
    when = [(dt.datetime.fromtimestamp(ts), t, s) for ts, t, s in P]
    pday = collections.Counter(w.date().isoformat() for w, _, _ in when)
    active = {d for d, *_ in usage} | set(pday)
    st = streaks(active, today)

    calls, shell, agents = [], [], []
    for d, nm, k in q(f"SELECT {LOCAL_DAY}, name, count(*) FROM toolcalls WHERE ts IS NOT NULL GROUP BY 1, 2"):
        calls.append((d, k))
        if nm.lower() in SHELL:
            shell.append((d, k))
        if nm.lower() in SUBAGENT:
            agents.append((d, k))

    seen, deep = collections.Counter(), []
    for w, t, s in when:
        seen[(t, s)] += 1
        deep.append((w.date().isoformat(), seen[(t, s)]))
    hour_days = lambda ok: [(w.date().isoformat(), 1) for w, _, _ in when if ok(w)]
    _, runs, slots = walked or activity(con)
    models = {}
    for m, ts in q("SELECT model, min(ts) FROM usage WHERE ts IS NOT NULL AND model NOT LIKE 'unknown%' GROUP BY 1"):
        lab = model_label(m)
        models[lab] = min(ts, models.get(lab, ts))
    tools = q("SELECT tool, min(ts) FROM (SELECT tool, ts FROM usage WHERE ts IS NOT NULL UNION ALL SELECT tool, ts FROM msgs WHERE ts IS NOT NULL) GROUP BY 1")

    series = {
        "tokens": _running([(d, t) for d, t, _, _ in usage]), "output": _running([(d, o) for d, _, o, _ in usage]),
        "cost": _running([(d, c or 0) for d, _, _, c in usage]),
        "streak": _running([(d.isoformat(), n) for d, n in streak_runs(active)], "max"), "days": _running([(d, 1) for d in active]),
        "prompts": _running(pday.items()), "bigday": _running(pday.items(), "max"), "deep": _running(deep, "max"),
        "calls": _running(calls), "shell": _running(shell), "agents": _running(agents),
        "solo": _running([(_day(s + length), length / 3600) for length, s, *_ in runs], "max"),
        "parallel": _running([(_day(k * 300), v) for k, v in slots.items()], "max"),
        "tools": _first_seen(tools), "models": _first_seen(models.items()),
        "projects": _first_seen(q("SELECT project, min(first_ts) FROM sessions WHERE project IS NOT NULL GROUP BY 1")),
        "night": _running(hour_days(lambda w: w.hour < 5)), "dawn": _running(hour_days(lambda w: 5 <= w.hour < 8)),
        "weekend": _running(hour_days(lambda w: w.weekday() >= 5)),
    }
    ach = []
    for fid, name, what, unit, steps in FAMILIES:
        s = series[fid]
        value = s[-1][1] if s else 0
        dates = [next((d for d, v in s if v >= step), None) if value >= step else None for step in steps]
        tier = sum(d is not None for d in dates)
        ach.append({"id": fid, "name": name, "icon": icons.FAMILIES[fid], "what": what, "unit": unit, "value": round(value, 2), "tier": tier,
                    "tier_name": TIERS[tier - 1] if tier else None, "on": dates[tier - 1] if tier else None,
                    "next": steps[tier] if tier < len(steps) else None, "steps": list(steps)})
    cost = sum(c or 0 for *_, c in usage)
    pace = sum(c or 0 for d, _, _, c in usage if d > (today - dt.timedelta(days=14)).isoformat()) / 14
    ach.sort(key=lambda a: -a["tier"])
    near = sorted((a for a in ach if a["next"] and a["value"]), key=lambda a: -a["value"] / a["next"])[:4]
    recent = [(a["on"], a["name"], a["tier_name"]) for a in ach if a["on"]]
    plan, value = accounts.plan(con, cfg) or (None, 0)
    return {
        "level": game.level(cost, pace), "quests": game.quests(con, today, activity, SUBAGENT), "closest": [a["id"] for a in near], "streak": st, "achievements": ach,
        "badges": sum(a["tier"] for a in ach), "badges_total": sum(len(a["steps"]) for a in ach),
        "latest": max(recent, default=None),
        "since": min(active) if active else None,
        "tools_used": [tool_names().get(t, t) for t, _ in sorted(tools, key=lambda r: r[1])],
        "plan": {"usd_month": plan, "value_30d": round(value, 2), "leverage": round(value / plan, 1)} if plan else None,
    }
