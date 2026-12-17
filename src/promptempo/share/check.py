"""The last check before a profile leaves this computer: only known fields with sane values get through.

The site checks again with the same rules. Nothing here trusts profile.py, so a bug there can't publish something private.
"""
from __future__ import annotations

import datetime as dt
import math
import re

from ..analysis import game, personas
from ..analysis.insights import FAMILIES
from ..collect import tool_names
from ..text import HIDDEN
from . import keys
from .profile import CALENDAR_DAYS, HANDLE, KIND, MONTHS, PHONE, WINDOWS
from .public import is_public_model

TOKENS = ("input", "output", "cache_read", "cache_write")
COUNTS = ("tokens", *TOKENS, "responses", "prompts", "calls", "active_days")
MONTH = re.compile(r"20\d\d-(0[1-9]|1[0-2])")
PER_DAY = {"tokens": 1e11, "output": 1e9, "responses": 1e6, "prompts": 5_000, "calls": 1e6, "cost": 1e5}
CLOCK_SKEW = 600
TIERS = {f[0]: len(f[4]) for f in FAMILIES}


class Rejected(ValueError):
    pass


def need(ok, why):
    if not ok:
        raise Rejected(why)


def num(v, lo=0, hi=1e15, whole=True):
    need(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v), "a number is missing or malformed")
    need(lo <= v <= hi, "a number is out of range")
    return int(v) if whole else round(float(v), 4)


def label(v, n=40):
    need(isinstance(v, str) and 0 < len(v) <= n and not HIDDEN.search(v), "a name is malformed")
    return v


def is_handle(v) -> bool:
    return isinstance(v, str) and bool(HANDLE.fullmatch(v)) and not PHONE.search(v)


def document(doc: dict, now: float) -> None:
    """Raise if the profile holds a field or a value that isn't meant to be public."""
    clean = profile(doc, now)
    extra = [k for k, v in doc.items() if k not in ("kind", "v", "to", "issued", "app", "signature") and clean.get(k) != v]
    if extra:
        raise ValueError(f"nothing sent: {', '.join(extra)} holds something that isn't meant to be public. This is a bug, please report it")


def profile(doc, now: float) -> dict:
    """The profile with nothing but what may be public. Unknown fields are dropped."""
    need(isinstance(doc, dict) and doc.get("kind") == KIND and doc.get("v") == 1, f"not a {KIND} v1 document")
    ok, _, reason = keys.verify(doc)
    need(ok, reason)
    need(is_handle(doc.get("handle")), "that handle isn't allowed")
    need(doc.get("crew") is None or is_handle(doc["crew"]), "that crew name isn't allowed")
    _recent(doc, now)
    code, lean = doc.get("type"), doc.get("lean")
    need(code is None or (isinstance(code, str) and code in personas.TYPES), "unknown vibe type")
    need(lean is None or (isinstance(lean, list) and len(lean) == 4), "malformed type detail")
    windows = _windows(doc.get("windows"))
    total = windows["all"]
    out = {"handle": doc["handle"], "crew": doc.get("crew"), "type": code, "lean": [num(v, 0, 1, whole=False) for v in lean] if lean else None,
           "windows": windows, "level": game.level(total["cost"])["n"] if "cost" in total else None,
           **_habits(doc, total["active_days"]), **_shares(doc)}
    if doc.get("months") is not None:
        out["months"] = _months(doc["months"], total)
    if doc.get("print") is not None:
        need(isinstance(doc["print"], str) and re.fullmatch(r"[0-9]{168}", doc["print"]), "malformed activity pattern")
        out["print"] = doc["print"]
    if doc.get("calendar") is not None:
        out["calendar"] = _calendar(doc["calendar"])
    return out


def _recent(doc, now):
    try:
        issued = dt.datetime.fromisoformat(doc["issued"]).timestamp()
    except (KeyError, TypeError, ValueError, OverflowError):
        raise Rejected("missing or malformed issue time") from None
    need(now - 86400 <= issued <= now + CLOCK_SKEW, "the issue time is off: check this computer's clock")


def _windows(sent) -> dict:
    need(isinstance(sent, dict) and set(sent) == set(WINDOWS) and all(isinstance(w, dict) for w in sent.values()), "missing totals")
    has_cost, out = "cost" in sent["all"], {}
    for k, days in WINDOWS.items():
        w = {c: num(sent[k].get(c)) for c in COUNTS}
        if has_cost:
            w["cost"] = num(sent[k].get("cost"), whole=False)
        need(sum(w[c] for c in TOKENS) == w["tokens"], "the kinds of tokens don't add up to the total")
        need(days is None or w["active_days"] <= days, "more active days than the period has")
        for c, cap in PER_DAY.items():
            need(w.get(c, 0) <= cap * max(1, w["active_days"]), f"{c} per day is beyond what's plausible")
        out[k] = w
    for short, long in (("7d", "30d"), ("30d", "all")):
        need(all(out[short][c] <= out[long][c] + 0.011 for c in out[short]), "a shorter period is larger than a longer one")
    return out


def _habits(doc, active_days: int) -> dict:
    s, b, r, since = doc.get("streak"), doc.get("badges") or {}, doc.get("records") or {}, doc.get("since")
    need(isinstance(s, dict) and isinstance(b, dict) and isinstance(r, dict), "malformed streak, badges or records")
    streak = {"current": num(s.get("current"), 0, 5000), "longest": num(s.get("longest"), 0, 5000)}
    need(streak["current"] <= streak["longest"] <= active_days, "the streak doesn't fit the active days")
    need(since is None or (isinstance(since, str) and MONTH.fullmatch(since)), "malformed start date")
    return {"streak": streak, "since": since, "badges": {k: num(v, 1, TIERS[k]) for k, v in b.items() if k in TIERS},
            "records": {"solo_hours": num(r.get("solo_hours", 0), 0, 1000, whole=False), "parallel": num(r.get("parallel", 0), 0, 1000),
                        "agent_hours": num(r.get("agent_hours", 0), 0, 1e7, whole=False)}}


def _shares(doc) -> dict:
    """Tools and models by name. Both can only be names we know, never the sender's own text."""
    names, out = tool_names(), {}
    for key in ("tools", "models"):
        rows = doc.get(key)
        if rows is None:
            continue
        need(isinstance(rows, list) and len(rows) <= 12 and all(isinstance(x, dict) for x in rows), f"malformed {key}")
        out[key] = [{"name": label(x.get("name")), "share": num(x.get("share"), 0, 1, whole=False)} for x in rows]
        for clean, x in zip(out[key], rows):
            if key == "tools":
                clean["id"] = x.get("id") if x.get("id") in names else "other"
                clean["name"] = names.get(clean["id"], "Other")
            elif not is_public_model(clean["name"]):
                clean["name"] = "Other"
    return out


def _months(rows, total: dict) -> list[dict]:
    need(isinstance(rows, list) and len(rows) <= MONTHS and all(isinstance(m, dict) and MONTH.fullmatch(str(m.get("month"))) for m in rows), "malformed months")
    need([m["month"] for m in rows] == sorted({m["month"] for m in rows}), "the months are out of order")
    has_cost, out = "cost" in total, []
    for m in rows:
        row = {"month": m["month"], **{c: num(m.get(c)) for c in ("tokens", *TOKENS, "prompts", "calls")}}
        if has_cost:
            row["cost"] = num(m.get("cost"), whole=False)
        need(sum(row[c] for c in TOKENS) == row["tokens"], "the kinds of tokens don't add up to the total")
        out.append(row)
    for c in ("tokens", "prompts", "calls", *(["cost"] if has_cost else [])):
        need(sum(m[c] for m in out) <= total[c] + 0.01 * len(out) + 0.011, "the months add up to more than the total")
    return out


def _calendar(c) -> dict:
    need(isinstance(c, dict) and isinstance(c.get("days"), str) and re.fullmatch(r"[0-4]{%d}" % CALENDAR_DAYS, c["days"]), "malformed calendar")
    try:
        return {"end": dt.date.fromisoformat(c.get("end")).isoformat(), "days": c["days"]}
    except (TypeError, ValueError):
        raise Rejected("malformed calendar") from None
