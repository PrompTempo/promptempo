"""Line icons (Lucide, ISC license, data/LUCIDE_LICENSE), stored as bare SVG shapes on a 24x24 grid.

`svg()` for pages and badges, `strokes()` as plain point lists for the Pillow image cards.
"""
from __future__ import annotations

import functools
import json
import math
import re
from importlib import resources

TYPES = {
    "NTAM": "ghost", "NTAS": "car", "NTHM": "wrench", "NTHS": "siren", "NVAM": "flask-conical", "NVAS": "drafting-compass",
    "NVHM": "feather", "NVHS": "mail", "DTAM": "tower-control", "DTAS": "rocket", "DTHM": "drill", "DTHS": "crosshair",
    "DVAM": "hard-hat", "DVAS": "clipboard-check", "DVHM": "graduation-cap", "DVHS": "pen-line",
}
AXES = {"N": "moon", "D": "sun", "T": "message-square", "V": "scroll-text", "A": "plane", "H": "hand", "M": "route", "S": "zap"}
FAMILIES = {
    "tokens": "flame-kindling", "output": "pen-tool", "cost": "receipt", "streak": "flame", "days": "calendar-days", "prompts": "messages-square",
    "bigday": "battery-warning", "deep": "rabbit", "calls": "bot", "shell": "terminal", "agents": "network", "solo": "bike", "parallel": "disc-3",
    "tools": "blocks", "models": "library", "projects": "folder-plus", "night": "moon-star", "dawn": "sunrise", "weekend": "calendar-off",
}
TIER_INK = ("#c98b5b", "#b9c0cc", "#e0b23e", "#8fd3e8")           # bronze, silver, gold, platinum
METRICS = {"cost": "circle-dollar-sign", "tokens": "binary", "output": "pen-line", "prompts": "message-square", "calls": "wrench", "streak": "flame",
           "level": "gauge", "solo": "timer", "parallel": "layers", "cache": "database", "badges": "medal", "rank": "trophy", "days": "calendar-days"}
# Ranks heat up as they go: dull ember, orange, yellow, then teal and blue for the hottest star. Each color reads
# at 3:1 or better on light and dark backgrounds. The toaster isn't from Lucide, which has none.
RANKS = {
    "Spark": ("zap", "#a06a5c"), "Pilot Light": ("flame", "#c8473a"), "Toaster": ("toaster", "#d9541e"), "Space Heater": ("heater", "#cf6600"),
    "Workstation": ("pc-case", "#b27700"), "Server Rack": ("server", "#948000"), "Data Center": ("building-2", "#2f9090"), "Substation": ("utility-pole", "#568ab0"),
    "Power Plant": ("factory", "#398ace"), "National Grid": ("waypoints", "#2f7de0"), "Small Star": ("sun", "#5468f0"),
}


@functools.lru_cache(None)
def shapes() -> dict[str, str]:
    return json.loads(resources.files("promptempo").joinpath("data/icons.json").read_text())


def svg(name: str, size: float = 18, stroke: float = 1.5, color: str = "currentColor", at: tuple[float, float] | None = None) -> str:
    pos = f' x="{at[0]:g}" y="{at[1]:g}"' if at else ""
    return (f'<svg{pos} width="{size:g}" height="{size:g}" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{stroke * 24 / size:.3g}" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{shapes()[name]}</svg>')


# ---- SVG shapes -> point lists ---------------------------------------------------------

def _arc(x0, y0, rx, ry, rot, large, sweep, x1, y1, n=14):
    """SVG elliptical arc as points (the conversion from the SVG specification, appendix B.2.4)."""
    if rx == 0 or ry == 0 or (x0, y0) == (x1, y1):
        return [(x1, y1)]
    p, c, s = math.radians(rot), math.cos(math.radians(rot)), math.sin(math.radians(rot))
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    xp, yp = c * dx + s * dy, -s * dx + c * dy
    rx, ry = abs(rx), abs(ry)
    lam = xp * xp / (rx * rx) + yp * yp / (ry * ry)
    if lam > 1:
        rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    den = rx * rx * yp * yp + ry * ry * xp * xp
    k = math.sqrt(max(0, (rx * rx * ry * ry - den) / den)) * (-1 if large == sweep else 1)
    cxp, cyp = k * rx * yp / ry, -k * ry * xp / rx
    cx, cy = c * cxp - s * cyp + (x0 + x1) / 2, s * cxp + c * cyp + (y0 + y1) / 2
    a0 = math.atan2((yp - cyp) / ry, (xp - cxp) / rx)
    da = math.atan2((-yp - cyp) / ry, (-xp - cxp) / rx) - a0
    if sweep and da < 0:
        da += 2 * math.pi
    if not sweep and da > 0:
        da -= 2 * math.pi
    return [(cx + rx * math.cos(a0 + da * i / n) * math.cos(p) - ry * math.sin(a0 + da * i / n) * math.sin(p),
             cy + rx * math.cos(a0 + da * i / n) * math.sin(p) + ry * math.sin(a0 + da * i / n) * math.cos(p)) for i in range(1, n + 1)]


def _numbers(s, arc=False):
    """Split path arguments; arc flags may be written without separators (a1 1 0 01.5 2)."""
    out, i, num = [], 0, re.compile(r"[\s,]*([-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?)")
    while m := (re.compile(r"[\s,]*([01])").match(s, i) if arc and len(out) % 7 in (3, 4) else num.match(s, i)):
        out.append(float(m.group(1)))
        i = m.end()
    return out


def _path(d):
    lines, cur, x, y, sx, sy, ctrl = [], [], 0.0, 0.0, 0.0, 0.0, None
    need = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
    for cmd, args in re.findall(r"([a-zA-Z])([^a-zA-Z]*)", d):
        up, rel = cmd.upper(), cmd.islower()
        v = _numbers(args, up == "A")
        for j in range(0, max(1, len(v)), need[up] or 1):
            a = v[j:j + need[up]]
            ox, oy = (x, y) if rel else (0, 0)
            last, ctrl = ctrl, None
            if up == "Z":
                cur.append((sx, sy))
                x, y = sx, sy
            elif up == "M" and j == 0:
                if len(cur) > 1:
                    lines.append(cur)
                x, y = a[0] + ox, a[1] + oy
                sx, sy, cur = x, y, [(x, y)]
            elif up in "MLHVT":
                x, y = (a[0] + ox, y) if up == "H" else (x, a[0] + oy) if up == "V" else (a[0] + ox, a[1] + oy)
                cur.append((x, y))
            elif up == "A":
                pts = _arc(x, y, a[0], a[1], a[2], bool(a[3]), bool(a[4]), a[5] + ox, a[6] + oy)
                cur += pts
                x, y = a[5] + ox, a[6] + oy
            else:
                q = [(a[i] + ox, a[i + 1] + oy) for i in range(0, len(a), 2)]
                if up == "S":
                    q.insert(0, (2 * x - last[0], 2 * y - last[1]) if last else (x, y))
                if up == "Q":
                    c, e = q
                    q = [(x + 2 / 3 * (c[0] - x), y + 2 / 3 * (c[1] - y)), (e[0] + 2 / 3 * (c[0] - e[0]), e[1] + 2 / 3 * (c[1] - e[1])), e]
                p0, (p1, p2, p3) = (x, y), q
                for i in range(1, 13):
                    t = i / 12
                    cur.append(tuple((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * p1[k] + 3 * (1 - t) * t * t * p2[k] + t ** 3 * p3[k] for k in (0, 1)))
                (x, y), ctrl = p3, p2
    return lines + ([cur] if len(cur) > 1 else [])


@functools.lru_cache(None)
def strokes(name: str) -> tuple:
    """The icon as lines of (x, y) points on the 24x24 grid."""
    out = []
    for tag, attrs in re.findall(r"<(\w+)([^>]*?)/?>", shapes()[name]):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        f = lambda k, d=0.0: float(a.get(k, d))
        if tag == "path":
            out += _path(a["d"])
        elif tag == "line":
            out.append([(f("x1"), f("y1")), (f("x2"), f("y2"))])
        elif tag in ("polyline", "polygon"):
            n = _numbers(a["points"])
            pts = list(zip(n[::2], n[1::2]))
            out.append(pts + pts[:1] if tag == "polygon" else pts)
        elif tag in ("circle", "ellipse"):
            rx, ry = (f("r"), f("r")) if tag == "circle" else (f("rx"), f("ry"))
            out.append([(f("cx") + rx * math.cos(i * math.pi / 20), f("cy") + ry * math.sin(i * math.pi / 20)) for i in range(41)])
        elif tag == "rect":
            x, y, w, h, r = f("x"), f("y"), f("width"), f("height"), f("rx", f("ry"))
            out += _path(f"M{x + r} {y}H{x + w - r}A{r} {r} 0 0 1 {x + w} {y + r}V{y + h - r}A{r} {r} 0 0 1 {x + w - r} {y + h}"
                         f"H{x + r}A{r} {r} 0 0 1 {x} {y + h - r}V{y + r}A{r} {r} 0 0 1 {x + r} {y}Z")
    return tuple(tuple(p) for p in out)
