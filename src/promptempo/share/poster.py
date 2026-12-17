"""Pictures of a period's usage as PNG, in sizes that suit the common networks."""
from __future__ import annotations

import collections
import datetime as dt
import math

from .. import accounts, brand
from ..analysis import insights
from ..analysis.periods import LOCAL_DAY, period, resolve_range, where
from ..collect import all_adapters
from ..config import Config
from ..text import compact, money
from . import flex, keys, wrapped
from .canvas import Canvas, at_handle, short_date

TEMPLATES = {
    "type": {"name": "Vibe type", "description": "Your type, vibeprint dial and headline numbers. The one to post.", "size": (1080, 1350)},
    "link": {"name": "Link card", "description": "The same, wide: X, Bluesky, Discord, a README.", "size": (1200, 630)},
    "typestory": {"name": "Vibe type story", "description": "The same, tall, with all four axes.", "size": (1080, 1920)},
    "wrapped": {"name": "Year in review", "description": "What your subscription was worth this year, and when you prompt.", "size": (1080, 1350)},
    "wrappedstory": {"name": "Year in review, tall", "description": "The same for stories, with your vibe type.", "size": (1080, 1920)},
    "summary": {"name": "Summary", "description": "Totals, daily chart, tools and models. Portrait for LinkedIn / Instagram.", "size": (1080, 1350)},
    "square": {"name": "Square", "description": "Hero number with a daily chart. Works everywhere.", "size": (1080, 1080)},
    "story": {"name": "Story", "description": "Tall format for stories: big numbers, top tools and habits.", "size": (1080, 1920)},
    "calendar": {"name": "Calendar", "description": "A year of activity as a heatmap. Link-preview size for X / Bluesky.", "size": (1200, 630)},
}

def hour_label(h):
    if h is None:
        return "–"
    return "12 am" if h == 0 else f"{h} am" if h < 12 else "12 pm" if h == 12 else f"{h - 12} pm"


def tool_colors(series):
    order = {a.id: i for i, a in enumerate(all_adapters())}
    return lambda tid: series[order.get(tid, 7) % 8]


def daily_by_tool(con, start, end, tools=None):
    w, a = where(start, end, tools)
    out = collections.defaultdict(dict)
    for d, t, c in con.execute(f"SELECT {LOCAL_DAY}, tool, sum(cost) FROM usage WHERE {w} GROUP BY 1, 2", a):
        out[d][t] = c or 0
    return out


# ---- shared blocks -----------------------------------------------------------------

def header(cv, x, y, w, label, handle):
    cv.logo(x, y, 56)
    cv.text((x + 72, y + 6), brand.DISPLAY, 30, weight="SemiBold")
    cv.text((x + 72, y + 42), brand.TAGLINE, 15, cv.t["muted"])
    cv.text((x + w, y + 8), label, 22, cv.t["ink2"], weight="Medium", anchor="ra")
    if handle:
        cv.text((x + w, y + 40), at_handle(handle), 17, cv.t["muted"], mono=True, anchor="ra")


def footer(cv, x, y, w):
    try:
        fp = keys.load_or_create()[1]["fingerprint"]
    except Exception:       # signing is optional for an image
        fp = None
    cv.rect(x, y - 18, w, 1, cv.t["grid"])
    left = f"API-equivalent cost at list prices · generated {short_date(dt.date.today())}, {dt.date.today().year}"
    cv.text((x, y), left, 14, cv.t["muted"])
    if fp:
        cv.text((x + w, y), f"key {fp}", 14, cv.t["muted"], mono=True, anchor="ra")


def stat_tiles(cv, x, y, w, items, cols=3, h=118):
    gap = 14
    tw = (w - gap * (cols - 1)) / cols
    for i, (label, value, sub) in enumerate(items):
        cx, cy = x + (i % cols) * (tw + gap), y + (i // cols) * (h + gap)
        cv.rect(cx, cy, tw, h, cv.t["card"], r=16)
        cv.text((cx + 22, cy + 20), label, 16, cv.t["ink2"])
        cv.text((cx + 22, cy + 46), value, 34, weight="SemiBold")
        if sub:
            cv.text((cx + 22, cy + 88), sub, 13, cv.t["muted"], mono=True)
    rows = math.ceil(len(items) / cols)
    return y + rows * h + (rows - 1) * gap


def daily_chart(cv, x, y, w, h, days, per_day, color_of):
    """Stacked bars per day by tool, with a light baseline and the peak labelled."""
    n = max(1, len(days))
    totals = [sum(per_day.get(d, {}).values()) for d in days]
    mx = max(totals + [0.01])
    band = w / n
    bw = max(2, min(26, band * 0.68))
    cv.rect(x, y + h, w, 1.5, cv.t["grid"])
    peak = totals.index(max(totals)) if any(totals) else None
    for i, d in enumerate(days):
        acc = 0.0
        segs = sorted(per_day.get(d, {}).items(), key=lambda kv: kv[0])
        bx = x + band * i + (band - bw) / 2
        for j, (tid, v) in enumerate(segs):
            seg_h = v / mx * (h - 30)
            top = y + h - acc - seg_h
            if j == len(segs) - 1:
                cv.bar_up(bx, top, bw, seg_h - (1.5 if j else 0), color_of(tid), r=min(5, bw / 2))
            else:
                cv.rect(bx, top + 1.5, bw, max(0, seg_h - 1.5), color_of(tid))
            acc += seg_h
        if i == peak:
            cv.text((bx + bw / 2, y + h - acc - 10), money(totals[i]), 15, cv.t["ink"], weight="Medium", anchor="md")
    if days:
        f = lambda s: short_date(dt.date.fromisoformat(s))
        cv.text((x, y + h + 12), f(days[0]), 14, cv.t["muted"], mono=True)
        cv.text((x + w, y + h + 12), f(days[-1]), 14, cv.t["muted"], mono=True, anchor="ra")


def tool_bars(cv, x, y, w, tools, color_of, rows=4, metric="cost"):
    tools = [t for t in tools if (t.get(metric) or 0) > 0][:rows]
    if not tools:
        return y
    mx = max(t[metric] for t in tools)
    for t in tools:
        cv.rect(x, y + 4, 12, 12, color_of(t["id"]), r=3)
        cv.text((x + 22, y), t["name"], 19, weight="Medium")
        val = money(t["cost"]) if metric == "cost" else f"{t.get(metric, 0):,} prompts"
        cv.text((x + w, y), val, 19, cv.t["ink"], weight="Medium", anchor="ra")
        cv.rect(x, y + 32, w, 8, cv.t["grid"], r=4)
        cv.rect(x, y + 32, max(8, w * t[metric] / mx), 8, color_of(t["id"]), r=4)
        y += 58
    return y


def days_between(s, e, data_days):
    start = dt.date.fromisoformat(max(s, min(data_days))) if data_days else dt.date.fromisoformat(s)
    end = dt.date.fromisoformat(e)
    if (end - start).days > 120:
        start = end - dt.timedelta(days=89)
    return [(start + dt.timedelta(n)).isoformat() for n in range((end - start).days + 1)]


# ---- templates ---------------------------------------------------------------------

def render(con, cfg: Config, template="summary", rng="30d", start=None, end=None, theme="dark", tools=None, handle=None, label=None) -> bytes:
    cfg.allow("cards")
    if template in ("wrapped", "wrappedstory"):     # always a calendar year, whatever range is picked
        return wrapped.render(wrapped.facts(con, cfg, int((end or dt.date.today().isoformat())[:4]), handle), template, theme)
    con = accounts.scoped(con, cfg)
    if template not in TEMPLATES:
        raise ValueError(f"unknown template {template!r}; choose from {', '.join(TEMPLATES)}")
    s, e, auto_label = resolve_range(rng, start, end)
    label = label or auto_label
    handle = handle or cfg.get("share.handle")
    if template in ("type", "link", "typestory"):
        # insights describe the whole person, so a tool filter doesn't apply
        return flex.render(flex.from_insights(insights.cached(con, cfg, s, e), label, handle, cfg.get("share.include.cost", True)), template, theme)
    p = period(con, s, e, tools)
    w, h = TEMPLATES[template]["size"]
    cv = Canvas(w, h, theme)
    cv.gradient()
    color_of = tool_colors(cv.t["series"])
    data_days = [d for d, c, n, pr in p["daily"] if c or n or pr]
    return {"summary": _summary, "square": _square, "story": _story, "calendar": _calendar}[template](
        cv, con, p, s, e, label, handle, color_of, data_days, tools)


def _hero(cv, x, y, p, size=104):
    cv.text((x, y), "WHAT IT WOULD HAVE COST", 15, cv.t["muted"], mono=True)
    cv.text((x, y + 26), money(p["cost"]), size, weight="Bold")
    cv.text((x, y + 46 + size * 1.08), f"{p['prompts']:,} prompts  ·  {p['responses']:,} responses  ·  {p['tool_calls']:,} tool calls",
            20, cv.t["ink2"])


def _habits(p):
    days = max(1, p["days_in_range"])
    return [
        ("Active days", f"{p['active_days']}", f"of {days}"),
        ("Longest streak", f"{p['longest_streak']}d", "days in a row"),
        ("Busiest hour", hour_label(p["busiest_hour"]), "most prompts"),
        ("Output written", compact(p["tokens"]["output"]), "tokens"),
        ("Cache hit rate", f"{p['cache_hit_rate'] * 100:.0f}%" if p["cache_hit_rate"] else "–", "input from cache"),
        ("Per prompt", money(p["cost"] / p["prompts"]) if p["prompts"] else "–", "API-equivalent"),
    ]


def _summary(cv, con, p, s, e, label, handle, color_of, data_days, tools):
    W, M = cv.w, 64
    header(cv, M, 56, W - 2 * M, label, handle)
    _hero(cv, M, 168, p)
    y = stat_tiles(cv, M, 370, W - 2 * M, _habits(p))
    y += 40
    cv.text((M, y), "COST PER DAY", 15, cv.t["muted"], mono=True)
    days = days_between(s, e, data_days)
    daily_chart(cv, M, y + 30, W - 2 * M, 210, days, daily_by_tool(con, days[0], days[-1], tools), color_of)
    y += 300
    half = (W - 2 * M - 48) / 2
    cv.text((M, y), "TOOLS", 15, cv.t["muted"], mono=True)
    tool_bars(cv, M, y + 32, half, p["tools"], color_of, rows=3)
    cv.text((M + half + 48, y), "MODELS", 15, cv.t["muted"], mono=True)
    yy = y + 32
    for m in p["models"][:4]:
        cv.text((M + half + 48, yy), m["name"], 19, weight="Medium")
        cv.text((W - M, yy), money(m["cost"]), 19, cv.t["ink2"], anchor="ra")
        yy += 40
    calls = p["top_tool_calls"][:5]
    if calls and p["tool_calls"]:
        y = max(yy, y + 32 + 3 * 58) + 24
        cv.text((M, y), "WHAT THE AGENTS RAN", 15, cv.t["muted"], mono=True)
        x = M
        for c in calls:
            chip = f"{c['name']}  {c['calls'] / p['tool_calls'] * 100:.0f}%"
            cw = cv.width(chip, 17, "Medium") + 32
            if x + cw > W - M:
                break
            cv.rect(x, y + 30, cw, 40, cv.t["card"], r=20)
            cv.text((x + 16, y + 39), chip, 17, cv.t["ink"], weight="Medium")
            x += cw + 10
    footer(cv, M, cv.h - 46, W - 2 * M)
    return cv.png()


def _square(cv, con, p, s, e, label, handle, color_of, data_days, tools):
    W, M = cv.w, 64
    header(cv, M, 56, W - 2 * M, label, handle)
    _hero(cv, M, 190, p, size=120)
    days = days_between(s, e, data_days)
    daily_chart(cv, M, 470, W - 2 * M, 300, days, daily_by_tool(con, days[0], days[-1], tools), color_of)
    items = _habits(p)[:3]
    tw = (W - 2 * M) / 3
    for i, (lab, val, sub) in enumerate(items):
        cv.text((M + i * tw, 846), lab, 17, cv.t["ink2"])
        cv.text((M + i * tw, 874), val, 38, weight="SemiBold")
    footer(cv, M, cv.h - 46, W - 2 * M)
    return cv.png()


def _story(cv, con, p, s, e, label, handle, color_of, data_days, tools):
    W, M = cv.w, 72
    cv.logo(M, 96, 72)
    cv.text((M + 92, 104), brand.DISPLAY, 38, weight="SemiBold")
    cv.text((M + 92, 152), label, 22, cv.t["ink2"])
    if handle:
        cv.text((W - M, 112), at_handle(handle), 22, cv.t["muted"], mono=True, anchor="ra")
    y = 290
    for lab, val, sub in [("WHAT IT WOULD HAVE COST", money(p["cost"]), "at API list prices"),
                          ("PROMPTS I TYPED", f"{p['prompts']:,}", f"{p['responses']:,} model responses"),
                          ("TOOL CALLS BY AGENTS", f"{p['tool_calls']:,}", ", ".join(c["name"] for c in p["top_tool_calls"][:3]) or "")]:
        cv.text((M, y), lab, 18, cv.t["muted"], mono=True)
        cv.text((M, y + 30), val, 120, weight="Bold")
        cv.text((M, y + 168), sub, 22, cv.t["ink2"])
        y += 260
    cv.text((M, y), "TOOLS", 18, cv.t["muted"], mono=True)
    y = tool_bars(cv, M, y + 36, W - 2 * M, p["tools"], color_of, rows=4) + 30
    hab = _habits(p)
    y = stat_tiles(cv, M, y, W - 2 * M, [hab[1], hab[2], hab[4]], cols=3, h=124) + 56
    cv.text((M, y), "COST PER DAY", 18, cv.t["muted"], mono=True)
    days = days_between(s, e, data_days)
    chart_h = max(160, cv.h - 140 - (y + 40) - 40)
    daily_chart(cv, M, y + 40, W - 2 * M, chart_h, days, daily_by_tool(con, days[0], days[-1], tools), color_of)
    footer(cv, M, cv.h - 60, W - 2 * M)
    return cv.png()


def _calendar(cv, con, p, s, e, label, handle, color_of, data_days, tools):
    W, M = cv.w, 48
    header(cv, M, 40, W - 2 * M, "Past 12 months", handle)
    end = dt.date.fromisoformat(e)
    weeks = 53
    start = end - dt.timedelta(days=end.weekday()) - dt.timedelta(weeks=weeks - 1)     # a Monday
    w, a = where(start.isoformat(), end.isoformat(), tools)
    vals = {d: (c or 0) for d, c in con.execute(f"SELECT {LOCAL_DAY}, sum(cost) FROM usage WHERE {w} GROUP BY 1", a)}
    for d, n in con.execute(f"SELECT {LOCAL_DAY}, count(*) FROM msgs WHERE {w} AND role='user' GROUP BY 1", a):
        vals[d] = vals.get(d) or 0.001 * n          # chat-only days still light up, faintly
    nz = sorted(v for v in vals.values() if v > 0)
    stops = [nz[min(len(nz) - 1, int(q * len(nz)))] for q in (0.15, 0.3, 0.45, 0.6, 0.75, 0.9)] if nz else []
    seq = cv.t["seq"]

    def color(v):
        if not v or v <= 0:
            return seq[0]
        i = next((k for k, s_ in enumerate(stops) if v <= s_), len(stops))
        return seq[min(7, 1 + i)]

    gx, gy = M + 40, 170
    pitch = (W - M - gx) / weeks
    cell = pitch * 0.84
    last_m = None
    for wk in range(weeks):
        for wd in range(7):
            day = start + dt.timedelta(days=wk * 7 + wd)
            if day > end:
                continue
            x, y = gx + wk * pitch, gy + wd * pitch
            cv.rect(x, y, cell, cell, color(vals.get(day.isoformat())), r=3)
        first = start + dt.timedelta(days=wk * 7)
        if first.month != last_m and (first.day <= 7 or wk == 0):
            if wk < weeks - 2:
                cv.text((gx + wk * pitch, gy - 24), first.strftime("%b"), 14, cv.t["muted"], mono=True)
            last_m = first.month
    for wd, lab in ((0, "Mon"), (2, "Wed"), (4, "Fri")):
        cv.text((gx - 10, gy + wd * pitch + 2), lab, 13, cv.t["muted"], mono=True, anchor="ra")
    yb = gy + 7 * pitch + 34
    year = period(con, start.isoformat(), end.isoformat(), tools)
    stats = [("Cost, past year", money(year["cost"])), ("Prompts", f"{year['prompts']:,}"), ("Active days", f"{year['active_days']}"),
             ("Longest streak", f"{year['longest_streak']} days"), ("Tool calls", compact(year["tool_calls"]))]
    tw = (W - 2 * M) / len(stats)
    for i, (lab, val) in enumerate(stats):
        cv.text((M + i * tw, yb), lab, 15, cv.t["ink2"])
        cv.text((M + i * tw, yb + 22), val, 30, weight="SemiBold")
    footer(cv, M, cv.h - 34, W - 2 * M)
    return cv.png()


def templates():
    return [{"id": k, "name": v["name"], "description": v["description"], "width": v["size"][0], "height": v["size"][1]}
            for k, v in TEMPLATES.items()]
