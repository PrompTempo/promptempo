"""A year in one picture (`pt wrapped`): what the year would have cost at API prices next to what the
subscription costs, and the hours and weekdays it happened. Made on this computer, never sent anywhere.
Only accounts that may be shared count, and it holds no title, project or account name."""
from __future__ import annotations

import datetime as dt
import math

from .. import accounts, icons
from ..analysis import insights, personas
from ..analysis.periods import midnight, period
from ..collect import tool_names
from ..config import Config
from ..text import compact, model_label, money
from .canvas import Canvas, fit, icon, short_date, stats_grid, top

SIZES = {"wrapped": (1080, 1350), "wrappedstory": (1080, 1920)}
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def facts(con, cfg: Config, year: int, handle: str | None = None, today: dt.date | None = None) -> dict:
    """`con` is the full database; everything but the subscription's cover is read through the sharing filter."""
    today = today or dt.date.today()
    first, last = dt.date(year, 1, 1), min(today, dt.date(year, 12, 31))
    if first > today:
        raise ValueError(f"{year} hasn't started yet")
    shared = accounts.scoped(con, cfg)
    ins = insights.cached(shared, cfg, first.isoformat(), last.isoformat())
    p = ins["period"]
    if not p["prompts"] and not p["responses"]:
        raise ValueError(f"nothing was recorded in {year}")
    with_cost = cfg.get("share.include.cost", True) and p["cost"] > 0
    lo, hi = midnight(first), midnight(last, 1) - 1e-3
    plan = accounts.plan(con, cfg, (lo, hi), shared) if with_cost else None
    months = 0
    if plan and plan[1] > 0:
        began = shared.execute("SELECT min(ts) FROM usage WHERE ts BETWEEN ? AND ? AND cost>0", (lo, hi)).fetchone()[0]
        months = last.month - dt.datetime.fromtimestamp(began).month + 1
    most = lambda col: shared.execute(f"SELECT {col}, total(cost) FROM usage WHERE ts BETWEEN ? AND ? AND cost>0 AND {col} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 1", (lo, hi)).fetchone()
    tool, model = most("tool"), most("model")
    return {
        "year": year, "whole": last == dt.date(year, 12, 31), "to": short_date(last), "handle": handle or cfg.get("share.handle"),
        "cost": p["cost"] if with_cost else None, "tokens": p["tokens"],
        "plan": {"usd_month": plan[0], "value": round(plan[1], 2), "months": months, "times": round(plan[1] / (plan[0] * months), 1)} if months else None,
        "prompts": p["prompts"], "calls": p["tool_calls"], "days": p["active_days"],
        "streak": period(shared, first.isoformat(), last.isoformat())["longest_streak"],
        "tool": tool and tool_names().get(tool[0], "Other"), "model": model and model_label(model[0]),
        "type": ins["persona"] and ins["persona"]["code"], "grid": p["grid"],
    }


def words(f: dict) -> tuple[str, str, str]:
    """(line above, the number, line below)"""
    if f["plan"]:
        return f"My {_plain(f['plan']['usd_month'])}/month subscription gave me", money(f["plan"]["value"]), f"of API value in {f['year']}"
    if f["cost"]:
        return "I used", money(f["cost"]), f"of AI at API prices in {f['year']}"
    return "I went through", compact(f["tokens"]), f"tokens in {f['year']}"


def _plain(v: float) -> str:
    return f"${v:,.0f}" if float(v).is_integer() else f"${v:,.2f}"


def text(f: dict) -> str:
    """The post to go with the picture."""
    a, n, b = words(f)
    more = f"{f['prompts']:,} prompts, {compact(f['calls'])} tool calls, {f['days']} days" + (f", mostly {f['tool']}" if f["tool"] else "")
    kind = f"My AI coding type: {personas.TYPES[f['type']][0]}" if f["type"] else None
    return "\n".join(x for x in (f"{a} {n} {b}", "", more, kind, "", "What was yours? Made with Promptempo") if x is not None)


def render(f: dict, kind="wrapped", theme="dark") -> bytes:
    W, H = SIZES[kind]
    cv, M, tall = Canvas(W, H, theme), 64, kind == "wrappedstory"
    top(cv, f"{f['year']} Wrapped", f["handle"], M, 52)
    above, number, below = words(f)
    y = 300 if tall else 186
    if f["handle"]:
        cv.text((M, y - 44), f"{f['year']} Wrapped", 26, cv.t["accent"], weight="Medium")
    cv.text((M, y), above, fit(cv, above, 46, W - 2 * M, "Medium"), weight="Medium")
    size = fit(cv, number, 230 if tall else 208, W - 2 * M, "SemiBold")
    cv.text((M - size * 0.04, y + 46 + size), number, size, weight="SemiBold", anchor="ls")
    y += size + 82
    cv.text((M, y), below, 46, weight="Medium")
    y += 66
    pl = f["plan"]
    if pl and pl["times"] >= 1.5:
        cv.text((M, y), f"{pl['times']:g}× what {'a month' if pl['months'] == 1 else str(pl['months']) + ' months'} of it cost", 28, cv.t["ink2"])
    y += 108 if tall else 74
    y = _print(cv, M, y, W - 2 * M, f["grid"], 46 if tall else 40) + (90 if tall else 44)
    if tall and f["type"]:
        icon(cv, icons.TYPES[f["type"]], M + 40, y + 44, 80, cv.t["accent"])
        cv.text((M + 112, y), personas.TYPES[f["type"]][0], 46, weight="SemiBold")
        cv.text((M + 112, y + 60), "My AI coding type", 24, cv.t["ink2"])
        y += 170
    stats = [("Prompts", f"{f['prompts']:,}"), ("Tool calls", compact(f["calls"])), ("Days with AI", str(f["days"])), ("Longest streak", f"{f['streak']} days" if f["streak"] != 1 else "1 day")]
    stats += [(k, v) for k, v in (("Top tool", f["tool"]), ("Top model", f["model"])) if v and v not in ("Other", "Unrecorded model")]
    if len(stats) == 5:
        stats.append(("Tokens", compact(f["tokens"])))
    cw = (W - 2 * M) / 3
    stats_grid(cv, M, y, W - 2 * M, stats, 3, min([fit(cv, v, 42, cw - 20, "SemiBold") for _, v in stats]), 130 if tall else 108)
    cv.text((M, H - 62), "Valued at API list prices" if f["cost"] else "Made on my own computer", 20, cv.t["muted"])
    cv.text((W - M, H - 62), "The whole year" if f["whole"] else f"Jan 1 to {f['to']}", 20, cv.t["muted"], anchor="ra")
    return cv.png()


def _print(cv: Canvas, x, y, w, grid, cell) -> float:
    """Weekdays down, hours across, darker or lighter by how many prompts. Returns where it ends."""
    left, gap, top = 62, 5, max((v for d in grid for v in d), default=0)
    cw = (w - left - gap * 23) / 24
    for d, row in enumerate(grid):
        cy = y + d * (cell + gap)
        cv.text((x, cy + cell / 2), DAYS[d], 18, cv.t["muted"], mono=True, anchor="lm")
        for h, v in enumerate(row):
            cv.rect(x + left + h * (cw + gap), cy, cw, cell, cv.t["seq"][math.ceil(math.sqrt(v / top) * 7) if v else 0], r=6)
    y += 7 * (cell + gap) + 8
    for h, name in ((0, "12 am"), (6, "6 am"), (12, "12 pm"), (18, "6 pm")):
        cv.text((x + left + h * (cw + gap), y), name, 18, cv.t["muted"], mono=True)
    cv.text((x + w, y), "When I prompt", 18, cv.t["muted"], anchor="ra")
    return y + 24
