"""Cards with your vibe type, your hours as a dial, and headline numbers."""
from __future__ import annotations

import math

from .. import brand, icons
from ..analysis import insights, personas
from ..analysis.game import rank_of
from ..text import compact, money
from .canvas import Canvas, S, at_handle, fit, icon, stats_grid, top, wrap

HOLE = 0.30                 # the dial's inner radius, as a share of the outer one
SIZES = {"type": (1080, 1350), "link": (1200, 630), "typestory": (1080, 1920)}


def from_insights(ins: dict, label: str, handle: str | None = None, with_cost=True) -> dict:
    """What a card shows, and nothing else."""
    p, who, streak = ins["period"], ins["persona"], ins["streak"]
    record = {r["id"]: r["value"] for r in ins["records"]}
    name, line = personas.TYPES[who["code"]] if who else ("Still warming up", f"A vibe type needs at least {insights.MIN_PROMPTS} prompts.")
    stats = [("API value", money(p["cost"])) if with_cost and p["cost"] else ("Tokens", compact(p["tokens"])),
             ("Prompts", f"{p['prompts']:,}"), ("Tool calls", compact(p["tool_calls"])),
             ("Streak", f"{streak['current']}d" if streak["current"] >= 2 else f"{streak['longest']}d best")]
    if record.get("solo", 0) >= 0.5:
        stats.append(("Longest solo run", f"{record['solo']:.1f}h"))
    if record.get("parallel", 0) >= 2:
        stats.append(("Sessions at once", str(record["parallel"])))
    return {"code": who and who["code"], "name": name, "line": line, "lean": [a["lean"] for a in who["axes"]] if who else [], "grid": p["grid"],
            "label": label, "handle": handle, "level": ins["level"]["n"] if with_cost else None, "stats": stats}


# ---- drawing ------------------------------------------------------------------------

def _cells(grid, size: float):
    """The vibeprint: a 24-hour dial with midnight at the top, hours clockwise, and a ring for each weekday, Monday
    inside. Gives each cell's activity, 0 to 7, and its outline from the middle (two radii, two angles)."""
    radius, gap = size / 2, max(2, size / 190)
    ring = radius * (1 - HOLE) / 7
    for i, ch in enumerate(insights.digits(v for day in grid for v in day)):
        day, hour = divmod(i, 24)
        r0, r1 = radius * HOLE + day * ring + gap / 2, radius * HOLE + (day + 1) * ring - gap / 2
        pad = gap / (r0 + r1)
        yield 0 if ch == "0" else 1 + min(6, (int(ch) - 1) * 7 // 9), (r0, r1, hour / 24 * math.tau + pad, (hour + 1) / 24 * math.tau - pad)


def _dial(cv: Canvas, cx: float, cy: float, size: float, grid):
    for step, (r0, r1, a0, a1) in _cells(grid, size):
        n = max(2, int((a1 - a0) * r1 / 6))
        arc = [a0 + (a1 - a0) * i / n for i in range(n + 1)]
        pts = [(cx + r1 * math.sin(a), cy - r1 * math.cos(a)) for a in arc] + [(cx + r0 * math.sin(a), cy - r0 * math.cos(a)) for a in reversed(arc)]
        cv.d.polygon([(x * S, y * S) for x, y in pts], fill=cv.t["seq"][step])


def _ticks(cv, cx, cy, size, px):
    r = size / 2 + px * 0.75
    for a, t, anchor in ((0, "12 am", "md"), (math.pi / 2, "6 am", "lm"), (math.pi, "12 pm", "ma"), (3 * math.pi / 2, "6 pm", "rm")):
        cv.text((cx + r * math.sin(a), cy - r * math.cos(a)), t, px, cv.t["muted"], mono=True, anchor=anchor)


def _axes(cv, x, y, w, m, px=22, pitch=62):
    """Four sliders: where you sit between the two ends of each axis."""
    for a, v in zip(personas.AXES, m["lean"]):
        hi = v >= 0.5
        cv.text((x, y), a["lo_name"], px, cv.t["muted"] if hi else cv.t["ink"], weight="Regular" if hi else "Medium")
        cv.text((x + w, y), a["hi_name"], px, cv.t["ink"] if hi else cv.t["muted"], weight="Medium" if hi else "Regular", anchor="ra")
        ty = y + px * 1.55
        cv.rect(x, ty, w, 4, cv.t["grid"], r=2)
        cv.rect(x + w / 2 - 1, ty - 3, 2, 10, cv.t["muted"])
        cx, r = x + w * min(0.985, max(0.015, v)), px * 0.36
        cv.d.ellipse([(cx - r) * S, (ty + 2 - r) * S, (cx + r) * S, (ty + 2 + r) * S], fill=cv.t["accent"])
        y += pitch
    return y


def render(m: dict, kind="type", theme="dark", url: str | None = None) -> bytes:
    w, h = SIZES[kind]
    cv = Canvas(w, h, theme)
    {"type": _type, "link": _link, "typestory": _story}[kind](cv, m, url)
    return cv.png()


def _hub(cv, m, cx, cy, size, px):
    """What sits in the middle of the dial: the type's icon over its code."""
    if m["code"]:
        icon(cv, icons.TYPES[m["code"]], cx, cy - px * 0.62, size, cv.t["accent"])
        cv.text((cx, cy + size * 0.62), m["code"], px, weight="Medium", mono=True, anchor="mm")


def type_card(code: str | None) -> bytes:
    """1200x630 link preview for a vibe type, with no personal numbers: the website serves these as files."""
    cv = Canvas(1200, 630, "dark")
    name, line = personas.TYPES[code] if code else (brand.DISPLAY, "What your AI coding would cost at API prices, and what kind of coder that makes you")
    cv.logo(64, 58, 44)
    cv.text((122, 80), brand.DISPLAY, 24, weight="SemiBold", anchor="lm")
    icon(cv, icons.TYPES.get(code, "gauge"), 980, 330, 250, cv.t["accent"], 1.3)
    if code:
        cv.text((64, 226), code, 30, cv.t["muted"], mono=True)
    cv.text((64, 270), name, fit(cv, name, 88, 740, "SemiBold"), weight="SemiBold")
    for i, ln in enumerate(wrap(cv, line, 30, 680)[:3]):
        cv.text((64, 396 + i * 42), ln, 30, cv.t["ink2"])
    return cv.png()


def _level(m) -> str:
    return f"Level {m['level']} {rank_of(m['level'])}  ·  " if m["level"] else ""


def _foot(cv, m, M, y, px, url):
    cv.text((M, y), _level(m) + m["label"], px, cv.t["muted"])
    cv.text((cv.w - M, y), url or "Dial: my prompts by hour and weekday", px, cv.t["muted"], anchor="ra")


def _type(cv, m, url):
    W, M = cv.w, 64
    top(cv, m["label"], m["handle"], M, 52)
    _dial(cv, W / 2, 438, 540, m["grid"])
    _ticks(cv, W / 2, 438, 540, 18)
    _hub(cv, m, W / 2, 438, 64, 36)
    cv.text((M, 772), m["name"], fit(cv, m["name"], 84, W - 2 * M, "SemiBold"), weight="SemiBold")
    for i, ln in enumerate(wrap(cv, m["line"], 28, W - 2 * M)[:2]):
        cv.text((M, 880 + i * 38), ln, 28, cv.t["ink2"])
    cv.rect(M, 968, W - 2 * M, 1, cv.t["grid"])
    stats_grid(cv, M, 1000, W - 2 * M, m["stats"][:6], 3, 44, 118)
    _foot(cv, m, M, cv.h - 64, 20, url)


def _link(cv, m, url):
    M, D = 52, 430
    cx = cv.w - M - D / 2 - 10
    cv.logo(M, M - 6, 44)
    cv.text((M + 58, M + 16), brand.DISPLAY, 24, weight="SemiBold", anchor="lm")
    _dial(cv, cx, cv.h / 2, D, m["grid"])
    _ticks(cv, cx, cv.h / 2, D, 16)
    _hub(cv, m, cx, cv.h / 2, 50, 28)
    tw = cx - D / 2 - 56 - M
    if m["handle"]:
        cv.text((M, 138), at_handle(m["handle"]), 28, cv.t["ink2"])
    cv.text((M, 176), m["name"], fit(cv, m["name"], 64, tw, "SemiBold"), weight="SemiBold")
    for i, ln in enumerate(wrap(cv, m["line"], 23, tw)[:2]):
        cv.text((M, 264 + i * 32), ln, 23, cv.t["ink2"])
    stats_grid(cv, M, 372, tw, m["stats"][:6], 3, 34, 92)
    cv.text((M, cv.h - 42), _level(m) + m["label"] + (f"  ·  {url}" if url else ""), 17, cv.t["muted"], anchor="lm")


def _story(cv, m, url):
    W, M = cv.w, 80
    top(cv, m["label"], m["handle"], M, 60)
    _dial(cv, W / 2, 620, 700, m["grid"])
    _ticks(cv, W / 2, 620, 700, 22)
    _hub(cv, m, W / 2, 620, 84, 46)
    cv.text((M, 1050), m["name"], fit(cv, m["name"], 92, W - 2 * M, "SemiBold"), weight="SemiBold")
    for i, ln in enumerate(wrap(cv, m["line"], 32, W - 2 * M)[:2]):
        cv.text((M, 1170 + i * 44), ln, 32, cv.t["ink2"])
    _axes(cv, M, 1290, W - 2 * M, m, 24, 70)
    stats_grid(cv, M, 1600, W - 2 * M, m["stats"][:6], 3, 46, 116)
    _foot(cv, m, M, cv.h - 70, 20, url)
