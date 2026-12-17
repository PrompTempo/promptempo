"""Public profile: the one document `pt publish` sends to a leaderboard. Anyone can read it there.

It holds totals, the vibe type, badges and (if allowed) tool and model shares, cost and the hours you
prompt. There is no field for a name, email, account, computer, title, project, path or prompt. It is
built from a filtered view (accounts.scoped) that has none of those either, leaves out accounts you
excluded, and shows models that aren't publicly known as "Other". The handle and the crew are the only free text.
check.py goes over it once more before it's sent, and `pt publish --dry-run` prints exactly what would be.

What it still says about you, and the setting that leaves it out:
  the weekdays and hours you prompt, on a scale of 0 to 9 over a year, in your own time    share.include.hours
  how active each day of the last 26 weeks was. Off unless you turn it on                  share.include.calendar
  what your usage would have cost                                                          share.include.cost
  totals per month                                                                         share.include.months
  which AI tools and models you use                                                        share.include.tools, .models
It goes under the handle you choose, so whoever knows that it's yours knows these things about you. `pt unpublish` takes it
down.
"""
from __future__ import annotations

import collections
import datetime as dt
import re

from .. import __version__, accounts, brand
from ..analysis import insights
from ..analysis.periods import LOCAL_DAY, between, midnight
from ..collect import tool_names
from ..config import Config
from ..text import model_label
from . import keys, public

KIND = f"{brand.NAME}.profile"
DELETE_KIND = f"{brand.NAME}.profile.delete"
HANDLE = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{0,22}[a-z0-9])$")
PHONE = re.compile(r"(?:\d[-_]?){7}")
WINDOWS = {"7d": 7, "30d": 30, "all": None}
CALENDAR_DAYS = 182
HOURS_DAYS = 365         # hours of the day are only ever worked out from the last year
MONTHS = 36
KINDS = {"input": "inp", "output": "out", "cache_read": "cread", "cache_write": "cw5+cw1"}


def clean_handle(h: str | None) -> str:
    h = (h or "").strip().lstrip("@").lower()
    if not HANDLE.match(h):
        raise ValueError("a handle is 2 to 24 letters, digits, - or _ and starts and ends with a letter or digit")
    if PHONE.search(h):
        raise ValueError("that handle looks like a phone number")
    return h


def clean_crew(c: str | None) -> str | None:
    return clean_handle(c) if c else None


def _window(con, lo: float, hi: float, with_cost: bool) -> dict:
    span, a = between(lo, hi), (lo, hi)
    cost, responses, *tok = con.execute(f"SELECT total(cost), count(*), {', '.join(f'coalesce(sum({c}),0)' for c in KINDS.values())} FROM usage WHERE {span}", a).fetchone()
    prompts = con.execute(f"SELECT count(*) FROM msgs WHERE role='user' AND {span}", a).fetchone()[0]
    calls = con.execute(f"SELECT count(*) FROM toolcalls WHERE {span}", a).fetchone()[0]
    days = con.execute(f"SELECT count(*) FROM (SELECT {LOCAL_DAY} FROM usage WHERE {span} UNION SELECT {LOCAL_DAY} FROM msgs WHERE role='user' AND {span})", a * 2).fetchone()[0]
    out = {"tokens": sum(tok), **dict(zip(KINDS, tok)), "responses": responses, "prompts": prompts, "calls": calls, "active_days": days}
    if with_cost:
        out["cost"] = round(cost, 2)
    return out


def _months(con, with_cost: bool) -> list[dict]:
    """Totals per calendar month, oldest first."""
    by: dict = {}
    blank = {"tokens": 0, **dict.fromkeys(KINDS, 0), "prompts": 0, "calls": 0, **({"cost": 0.0} if with_cost else {})}
    month = "strftime('%Y-%m', ts, 'unixepoch', 'localtime')"
    for m, cost, *tok in con.execute(f"SELECT {month}, total(cost), {', '.join(f'coalesce(sum({c}),0)' for c in KINDS.values())} FROM usage WHERE ts IS NOT NULL GROUP BY 1"):
        by[m] = {**blank, "tokens": sum(tok), **dict(zip(KINDS, tok)), **({"cost": round(cost, 2)} if with_cost else {})}
    for k, sql in (("prompts", "msgs WHERE role='user' AND ts IS NOT NULL"), ("calls", "toolcalls WHERE ts IS NOT NULL")):
        for m, n in con.execute(f"SELECT {month}, count(*) FROM {sql} GROUP BY 1"):
            by.setdefault(m, dict(blank))[k] = n
    return [{"month": m, **by[m]} for m in sorted(by)][-MONTHS:]


def _shares(con, inc: dict, tokens: int) -> dict:
    """How usage splits over tools and models: by API value, or by tokens if nothing has a price."""
    spent = con.execute("SELECT total(cost) FROM usage WHERE ts IS NOT NULL").fetchone()[0]
    amount, total = ("cost", spent) if spent > 0 else ("inp+out+cread+cw5+cw1", tokens or 1)
    split = lambda col: con.execute(f"SELECT {col}, total({amount}) FROM usage WHERE ts IS NOT NULL GROUP BY 1").fetchall()
    out: dict = {}
    if inc.get("tools", True):
        names, by = tool_names(), dict(split("tool"))
        for (t,) in con.execute("SELECT DISTINCT tool FROM msgs"):
            by.setdefault(t, 0)
        out["tools"] = [{"id": t, "name": names.get(t, "Other"), "share": round(v / total, 4)} for t, v in sorted(by.items(), key=lambda kv: -kv[1])][:12]
    if inc.get("models", True):
        models = collections.Counter()
        for m, v in split("model"):
            models[model_label(m)] += v
        out["models"] = [{"name": m, "share": round(v / total, 4)} for m, v in models.most_common(6)]
    return out


def _names(cfg: Config, handle: str | None, crew: str | None, real_name: bool) -> tuple[str, str | None]:
    """The handle and crew to show. Raises LooksPersonal if one gives your name away, unless real_name."""
    handle = clean_handle(handle or cfg.get("share.handle"))
    crew = clean_crew(crew if crew is not None else cfg.get("share.crew"))
    fine = cfg.get("share.real_name_ok") or []
    for name, what in ((handle, "handle"), (crew, "crew name")):
        if name and name not in fine and not real_name:
            public.check_name(name, what)
    return handle, crew


def body(con, cfg: Config, handle: str | None = None, crew: str | None = None, real_name=False) -> dict:
    """The unsigned profile."""
    handle, crew = _names(cfg, handle, crew, real_name)
    inc = cfg.get("share.include") or {}
    con = accounts.scoped(con, cfg)
    ins = insights.cached(con, cfg)
    now, today = dt.datetime.now(), dt.date.today()
    windows = {k: _window(con, midnight(today, 1 - n) if n else 0, now.timestamp(), inc.get("cost", True))
               for k, n in WINDOWS.items()}
    rec = {r["id"]: r["value"] for r in ins["records"]}
    out = {
        "kind": KIND, "v": 1, "issued": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "handle": handle, "crew": crew,
        "type": ins["persona"]["code"] if ins["persona"] else None,
        "lean": [a["lean"] for a in ins["persona"]["axes"]] if ins["persona"] else None,
        "level": ins["level"]["n"] if inc.get("cost", True) else None,      # levels are dollars, so they go together
        "streak": {"current": ins["streak"]["current"], "longest": ins["streak"]["longest"]},
        "since": ins["since"] and ins["since"][:7],             # the month is enough
        "badges": {a["id"]: a["tier"] for a in ins["achievements"] if a["tier"] and (a["id"] != "cost" or inc.get("cost", True))},
        "records": {"solo_hours": rec.get("solo", 0), "parallel": rec.get("parallel", 0), "agent_hours": ins["period"]["agent_hours"]},
        "windows": windows,
        "app": __version__,
    }
    out |= _shares(con, inc, windows["all"]["tokens"])
    if inc.get("hours", True):
        year = insights.cached(con, cfg, (today - dt.timedelta(days=HOURS_DAYS - 1)).isoformat())
        out["print"] = insights.digits(v for day in year["period"]["grid"] for v in day)         # 7 days x 24 hours, 0-9
    if inc.get("months", True):
        out["months"] = _months(con, inc.get("cost", True))
    if inc.get("calendar"):
        per = dict(con.execute(f"SELECT {LOCAL_DAY}, sum(inp+out+cread+cw5+cw1) FROM usage WHERE ts>=? GROUP BY 1", (midnight(today, 1 - CALENDAR_DAYS),)))
        days = [(today - dt.timedelta(days=CALENDAR_DAYS - 1 - i)).isoformat() for i in range(CALENDAR_DAYS)]
        out["calendar"] = {"end": today.isoformat(), "days": insights.digits(((per.get(d) or 0) ** 0.5 for d in days), 4)}
    return out


def build(con, cfg: Config, to: str, handle: str | None = None, crew: str | None = None, real_name=False) -> dict:
    """The signed profile, good for the site `to` and no other."""
    return keys.sign({**body(con, cfg, handle, crew, real_name), "to": to}, "leaderboard")


def build_delete(to: str, handle: str) -> dict:
    return keys.sign({"kind": DELETE_KIND, "v": 1, "to": to, "handle": clean_handle(handle),
                      "issued": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}, "leaderboard")
