"""The 16 vibe types. A type is four letters, one per axis, each measured from how you actually work:

  N / D   Night or Day        share of prompts typed between 9 pm and 5 am
  T / V   Terse or Verbose    median length of a prompt
  A / H   Autopilot / Hands-on   tool calls the agents make per prompt you type
  M / S   Marathon or Sprint  share of prompts typed inside long sessions

The cut-offs are fixed, so a type means the same thing on every machine. They were picked by hand,
not fitted to a population.
"""
from __future__ import annotations

from .. import icons

NIGHT_HOURS = (21, 22, 23, 0, 1, 2, 3, 4)
LONG_SESSION = 20           # prompts in one session that make it a marathon

# key, letter when at/above the cut, letter below, cut, scale (value shown as a full bar)
AXES = [
    {"id": "clock", "hi": "N", "lo": "D", "cut": 0.33, "max": 1.0, "hi_name": "Night", "lo_name": "Day",
     "what": "of prompts typed between 9 pm and 5 am"},
    {"id": "voice", "hi": "V", "lo": "T", "cut": 140, "max": 700, "hi_name": "Verbose", "lo_name": "Terse",
     "what": "characters in your median prompt"},
    {"id": "leash", "hi": "A", "lo": "H", "cut": 12, "max": 40, "hi_name": "Autopilot", "lo_name": "Hands-on",
     "what": "tool calls per prompt"},
    {"id": "pace", "hi": "M", "lo": "S", "cut": 0.5, "max": 1.0, "hi_name": "Marathon", "lo_name": "Sprint",
     "what": f"of prompts in sessions of {LONG_SESSION}+ prompts"},
]

TYPES = {
    "NTAM": ("Ghost Shift", "Three words at midnight, then the agents work until sunrise."),
    "NTAS": ("Drive-By", "Shows up late, drops one line, leaves with a finished branch."),
    "NTHM": ("Night Mechanic", "Short commands, both hands on the engine, long past bedtime."),
    "NTHS": ("Bat Signal", "Quick fixes at hours when nobody should be fixing anything."),
    "NVAM": ("Mad Scientist", "Writes down the whole experiment, then lets it run all night."),
    "NVAS": ("Midnight Architect", "Full spec after dark. Hands off. Lights out."),
    "NVHM": ("Insomniac Novelist", "Long prompts, long sessions, long nights."),
    "NVHS": ("Letter from 2 AM", "One careful, very long message, and then bed."),
    "DTAM": ("Air Traffic Control", "Clipped instructions, many planes, all of them landing."),
    "DTAS": ("Fire and Forget", "Says it once and is already doing something else."),
    "DTHM": ("Machinist", "Small precise adjustments, all day, until it fits."),
    "DTHS": ("Sniper", "One line. One change. Done before the coffee cools."),
    "DVAM": ("General Contractor", "Hands over the full blueprint and runs the site all day."),
    "DVAS": ("The Delegator", "Writes a proper brief, trusts the team, goes to lunch."),
    "DVHM": ("The Professor", "Explains everything, checks everything, has office hours."),
    "DVHS": ("The Editor", "Detailed notes, quick passes, strong opinions."),
}


def letter(axis: dict, value: float) -> str:
    return axis["hi"] if value >= axis["cut"] else axis["lo"]


def lean(axis: dict, value: float) -> float:
    """Where the value sits on the axis, 0..1, with the cut-off always at 0.5 (for drawing)."""
    if value >= axis["cut"]:
        return round(0.5 + 0.5 * min(1.0, (value - axis["cut"]) / (axis["max"] - axis["cut"])), 3)
    return round(0.5 * value / axis["cut"], 3)


def classify(values: dict) -> dict:
    """values: {axis id: measured number, or None when it isn't recorded} -> type with per-axis detail."""
    code, axes = "", []
    for a in AXES:
        v = values.get(a["id"])
        known = v is not None
        ch = letter(a, v) if known else a["lo"]
        code += ch
        axes.append({"id": a["id"], "letter": ch, "name": a["hi_name"] if ch == a["hi"] else a["lo_name"],
                     "hi": a["hi_name"], "lo": a["lo_name"], "value": round(v, 4) if known else None,
                     "lean": lean(a, v) if known else 0.5, "what": a["what"], "known": known, "icon": icons.AXES[ch]})
    name, line = TYPES[code]
    return {"code": code, "name": name, "line": line, "icon": icons.TYPES[code], "axes": axes}


def catalog() -> list[dict]:
    return [{"code": c, "name": n, "line": l, "icon": icons.TYPES[c]} for c, (n, l) in TYPES.items()]
