"""Build the dashboard payload from the database. This JSON is the contract between the collector and every page
of the dashboard. See docs/data-contract.md.

Dimension values are sent once in lookup arrays and referenced by index in compact fact rows.
Days are local-time calendar days, indexed into `days`.
"""
from __future__ import annotations

import bisect
import collections
import datetime as dt
import json
import os
import time

from .. import __version__, accounts, brand, icons, paths
from ..collect import all_adapters
from ..config import Config
from ..db import h64
from ..text import call_label, model_label
from . import game, insights, personas, pricing

CONTRACT_VERSION = 1
SHORTEST_RUN = 120                              # unattended stretches shorter than this aren't listed
QUARTER = 900                                   # time zones are whole quarter hours apart, so each one is in a single local hour
NO_PROJECT = "\u2014"


class Lookup(dict):
    """Numbers things in the order they first come up."""

    def __missing__(self, key) -> int:
        self[key] = n = len(self)
        return n


class Tally:
    """Adds up every response, message and tool call once, for all the tables the dashboard needs."""

    def __init__(self, con, cfg: Config, who: accounts.Resolver, tools: Lookup):
        self.con, self.cfg, self.who, self.tools = con, cfg, who, tools
        self.devices, self.projects, self.auths, self.models, self.names = (Lookup() for _ in range(5))
        self.model_info: dict = {}
        self.facts = collections.defaultdict(lambda: [0.0, 0, 0, 0, 0, 0, 0.0, 0.0, 0.0, 0.0])
        self.hourly = collections.defaultdict(lambda: [0.0, 0, 0, 0, 0, 0])
        self.usage: list = []               # one row per response
        self.prompts: list = []             # one row per prompt
        self.calls = collections.Counter()
        self.session_calls = collections.defaultdict(collections.Counter)
        self.session_work = collections.defaultdict(lambda: [0, 0])
        self.spoke = collections.defaultdict(lambda: ([], []))      # session -> when each response came, and from which model
        self.clock: dict = {}
        self.sessions = self._sessions()
        self._usage()
        self._messages()
        self._calls()

    def _when(self, ts: float) -> tuple[str, int]:
        """Local day and hour."""
        step = ts // QUARTER
        if step not in self.clock:
            t = dt.datetime.fromtimestamp(step * QUARTER)
            self.clock[step] = t.date().isoformat(), t.hour
        return self.clock[step]

    def _sessions(self) -> dict:
        out = {}
        for tool, sid, device, project, path, title, first, last, meta in self.con.execute(
                "SELECT tool, sid, device, project, project_path, title, first_ts, last_ts, meta FROM sessions").fetchall():
            out[tool, sid] = self._session(tool, sid, device, project, path, title, first, last, self.who.label(self.who.of(tool, sid)),
                                           bool(json.loads(meta or "{}").get("encrypted")))
        for tool, sid, prompts, replies in self.con.execute("SELECT tool, sid, sum(role='user'), sum(role='assistant') FROM msgs GROUP BY tool, sid"):
            if (tool, sid) in out:
                out[tool, sid].update(prompts=prompts or 0, replies=replies or 0)
        for tool, sid, n in self.con.execute("SELECT tool, sid, count(*) FROM toolcalls GROUP BY tool, sid"):
            if (tool, sid) in out:
                out[tool, sid]["tc"] = n
        return out

    def _session(self, tool, sid, device, project=None, path=None, title=None, first=None, last=None, auth="Not recorded", enc=False) -> dict:
        return {"tool": tool, "sid": sid, "device": device or self.cfg.device, "project": project or NO_PROJECT, "path": path, "title": title,
                "first": first, "last": last, "auth": auth, "enc": enc, "cost": 0.0, "n": 0, "prompts": 0, "replies": 0, "tc": 0}

    def _usage(self) -> None:
        auth: dict = {}
        for tool, sid, device, ts, model, inp, out, cr, cw5, cw1, cost, ci, co, ccr, ccw, priced, speed in self.con.execute(
                "SELECT tool, sid, device, ts, model, inp, out, cread, cw5, cw1, cost, c_in, c_out, c_cr, c_cw, priced, speed "
                "FROM usage WHERE ts IS NOT NULL ORDER BY ts").fetchall():
            key = (tool, sid)
            s = self.sessions.get(key)
            if s is None:
                s = self.sessions[key] = self._session(tool, sid, device, first=ts, last=ts)
            s["cost"] += cost
            s["n"] += 1
            day, hour = self._when(ts)
            if (model, tool) not in self.model_info:
                self.model_info[model, tool] = {"id": model, "label": model_label(model), "tool": self.tools[tool], "priced": priced or None}
            m, t, d = self.models[model, tool], self.tools[tool], self.devices[device or self.cfg.device]
            aid = self.who.of(tool, sid, ts)
            if aid not in auth:
                auth[aid] = self.who.label(aid)
            f = self.facts[day, t, m, self.projects[s["project"]], self.auths[auth[aid]], d]
            for i, v in enumerate((cost, 1, inp, out, cr, cw5 + cw1, ci, co, ccr, ccw)):
                f[i] += v
            h = self.hourly[day, hour, t, d]
            h[0] += cost
            h[1] += 1
            h[2] += out
            extra = (cw1, 1) if speed == "fast" else (cw1,) if cw1 else ()
            self.usage.append((key, round(ts, 3), m, inp, out, cr, cw5 + cw1, round(cost, 6), *extra))
            at, by = self.spoke[key]
            at.append(ts)
            by.append(m)

    def _messages(self) -> None:
        for tool, sid, device, ts, role, chars in self.con.execute("SELECT tool, sid, device, ts, role, chars FROM msgs WHERE ts IS NOT NULL"):
            h = self.hourly[(*self._when(ts), self.tools[tool], self.devices[device or self.cfg.device])]
            if role == "user":
                h[3] += 1
                h[5] += chars or 0
                self.prompts.append(((tool, sid), int(ts), chars))
            else:
                h[4] += 1

    def _calls(self) -> None:
        for tool, sid, ts, name in self.con.execute("SELECT tool, sid, ts, name FROM toolcalls WHERE ts IS NOT NULL"):
            key, n, day = (tool, sid), self.names[call_label(name)], self._when(ts)[0]
            self.calls[day, self.tools[tool], n] += 1
            self.session_calls[key][n] += 1
            at, by = self.spoke.get(key, ((), ()))
            model = by[max(0, bisect.bisect_right(at, ts) - 1)] if at else -1       # the model whose response made the call, by time
            work = self.session_work[key, day, model, self.who.of(tool, sid, ts)]
            work[0] += 1
            work[1] += (name or "").lower() in insights.EDITS


def what_if(pricer, used) -> dict:
    """List prices of models you could have used, read off the Pricer with probe requests so its own rules
    (long requests, cache writes) apply. rates[g] is for requests whose input is over g of the edges:
    [input, output, cache read, 5-minute cache write, 1-hour cache write], dollars per million tokens."""
    if not pricer:
        return {"edges": [], "fast": 1.0, "models": []}
    keys = list(dict.fromkeys([*used, *pricing.bundled().get("compare", [])]))
    edges = sorted({int(s["threshold"]) for k in keys for s in pricing.steps(pricer.models[k])})
    models = []
    for k in keys:
        rates = []
        for n in [1] + [e + 1 for e in edges]:
            probe = [pricer.cost(k, n, 1, 0, 0, 0)[0][0], pricer.cost(k, n, 1, 0, 0, 0)[0][1] * n, pricer.cost(k, 0, 0, n, 0, 0)[0][2],
                     pricer.cost(k, 0, 0, 0, n, 0)[0][3], pricer.cost(k, 0, 0, 0, 0, n)[0][3]]
            rates.append([round(c / n * 1e6, 6) for c in probe])
        models.append({"id": k, "label": model_label(k), "rates": rates})
    return {"edges": edges, "fast": pricer.rules.get("fast", 2.0), "models": models}


def _clock(ts) -> str | None:
    return dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else None


def _day(ts) -> str | None:
    return dt.date.fromtimestamp(ts).isoformat() if ts else None


def _tools(con) -> list[dict]:
    """Tools with data, in the order the app lists them, then any that aren't known here."""
    adapters = all_adapters()
    known = {a.id: (i, a) for i, a in enumerate(adapters)}
    used = {t for (t,) in con.execute("SELECT tool FROM sessions UNION SELECT tool FROM usage")}
    out = []
    for i, t in enumerate([t for t in known if t in used] + sorted(used - set(known))):
        at, a = known.get(t, (len(adapters) + i, None))
        out.append({"id": t, "name": a.name if a else t, "vendor": a.vendor if a else "", "token_data": a.token_data if a else True,
                    "experimental": a.experimental if a else True, "slot": at % 8})
    return out


def _session_rows(t: Tally, rows: list[dict], names: dict, account: dict, missing: set[int]) -> list[dict]:
    out = []
    for s in rows:
        key = s["tool"], s["sid"]
        hours = 0 if s["enc"] or not s["first"] else round(((s["last"] or s["first"]) - s["first"]) / 3600, 3)
        out.append({"tool": t.tools[s["tool"]], "sid": s["sid"], "device": t.devices[s["device"]],
                    "title": s["title"] or f"Untitled {names.get(s['tool'], s['tool'])} session", "project": s["project"], "path": s["path"],
                    "auth": s["auth"], "acct": account.get(t.who.of(*key), -1), "first": _clock(s["first"]), "last": _clock(s["last"]),
                    "firstd": _day(s["first"]), "lastd": _day(s["last"]), "hours": hours,
                    "n": s["n"], "prompts": s["prompts"], "replies": s["replies"], "tc": s["tc"], "cost": round(s["cost"], 4),
                    "enc": s["enc"], "gone": h64("name", s["sid"]) in missing,
                    "calls": [list(c) for c in t.session_calls[key].most_common(12)] if key in t.session_calls else []})
    return out


def _runs(con, tools: dict) -> list[dict]:
    """The last 300 collections."""
    out = []
    for rid, start, end, device, seen, read, skipped, missing, size, nu, nm, ns, nc, cost, total, by_tool, error in con.execute(
            "SELECT id, started, finished, device, files_seen, files_read, files_skipped, files_missing, bytes_read, new_usage, new_msgs, "
            "new_sessions, new_calls, new_cost, total_cost, by_tool, error FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 300"):
        out.append({"id": rid, "at": _clock(start), "ts": start, "dur": round((end or start) - start, 1), "device": device, "seen": seen,
                    "read": read, "skipped": skipped, "missing": missing, "bytes": size, "nu": nu, "nm": nm, "ns": ns, "nc": nc,
                    "cost": round(cost or 0, 4), "total": round(total or 0, 2), "err": bool(error),
                    "tools": {str(tools[t]): round(v.get("new_cost", 0), 4) for t, v in json.loads(by_tool or "{}").items() if t in tools}})
    return out


def _coverage(con, t: Tally, tool_ids: list[str]) -> list[dict]:
    """What was found for each tool."""
    count = lambda table: dict(con.execute(f"SELECT tool, count(*) FROM {table} GROUP BY tool").fetchall())
    files, usage, calls = count("files"), count("usage"), count("toolcalls")
    missing = dict(con.execute("SELECT tool, sum(missing_since IS NOT NULL) FROM files GROUP BY tool").fetchall())
    sessions, msgs = collections.Counter(), collections.Counter()
    for s in t.sessions.values():
        sessions[s["tool"]] += 1
        msgs[s["tool"]] += s["prompts"] + s["replies"]
    return [{"tool": t.tools[i], "sessions": sessions[i], "msgs": msgs[i], "usage": usage.get(i, 0), "calls": calls.get(i, 0),
             "files": files.get(i, 0), "missing": missing.get(i, 0)} for i in tool_ids]


def _prices(pricer, models: dict, tools: dict) -> list[dict]:
    out = []
    for model, tool in models if pricer else ():
        key, how = pricer.resolve(model)
        p = pricer.models.get(key) if key else None
        out.append({"model": model, "tool": tools[tool], "key": key, "how": how, "source": pricer.source.get(key) if key else None,
                    **{k: p.get(k) if p else None for k in ("input", "output", "cache_read")}})
    return out


def _game() -> dict:
    """The rules behind levels, types and badges, so the dashboard can apply them to a selection."""
    shown = ("id", "hi", "lo", "cut", "max", "hi_name", "lo_name", "what")
    return {"axes": [{k: a[k] for k in shown} | {"hi_icon": icons.AXES[a["hi"]], "lo_icon": icons.AXES[a["lo"]]} for a in personas.AXES],
            "ranks": [{"level": n, "name": name, "at": round(game.cost_at(n), 2), "icon": icons.RANKS[name][0], "color": icons.RANKS[name][1]} for n, name in game.RANKS],
            "tiers": insights.TIERS, "min_prompts": insights.MIN_PROMPTS, "idle": insights.IDLE,
            "night_hours": list(personas.NIGHT_HOURS), "long_session": personas.LONG_SESSION}


def _storage(cfg: Config) -> dict:
    db = paths.db_path()
    size = sum(os.path.getsize(p) for p in (str(db), f"{db}-wal") if os.path.exists(p))
    return {"db": str(db), "db_size": size, "config": str(cfg.path), "data_dir": str(paths.data_dir())}


def build(con, cfg: Config, pricer=None, unpriced=None, detections=None) -> dict:
    tools = _tools(con)
    tool_ids = [t["id"] for t in tools]
    index = Lookup({t: i for i, t in enumerate(tool_ids)})
    who = accounts.Resolver(con, cfg)
    t = Tally(con, cfg, who, index)

    today = dt.date.today()
    first = dt.date.fromisoformat(min((k[0] for k in t.hourly), default=today.isoformat()))
    days = [(first + dt.timedelta(n)).isoformat() for n in range((today - first).days + 1)]
    day = {d: i for i, d in enumerate(days)}
    rows = sorted(t.sessions.values(), key=lambda s: -s["cost"])
    session = {(s["tool"], s["sid"]): i for i, s in enumerate(rows)}
    people = accounts.overview(con, cfg, who)
    account = {a["id"]: i for i, a in enumerate(people)}
    missing = {n for (names,) in con.execute("SELECT names FROM files WHERE missing_since IS NOT NULL") for n in json.loads(names or "[]")}
    prices = _prices(pricer, t.model_info, index)

    return {
        "contract": CONTRACT_VERSION,
        "app": {"name": brand.NAME, "display": brand.DISPLAY, "version": __version__, "tagline": brand.TAGLINE},
        "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "generated_ts": time.time(), "today": today.isoformat(),
        "device": cfg.device, "tools": tools,
        "sessions": _session_rows(t, rows, {x["id"]: x["name"] for x in tools}, account, missing),
        "devices": list(t.devices), "days": days,
        "facts": [[day[d], *k, round(v[0], 5), *v[1:6], *(round(c, 5) for c in v[6:])] for (d, *k), v in t.facts.items() if d in day],
        "hourly": [[day[d], *k, round(v[0], 5), *v[1:]] for (d, *k), v in t.hourly.items() if d in day],
        "calls": [[day[d], *k, n] for (d, *k), n in t.calls.items() if d in day],
        "names": list(t.names), "projects": list(t.projects), "auths": list(t.auths),
        "models": [t.model_info[k] for k in t.models],
        "session_usage": [[session[k], *r] for k, *r in t.usage],
        # every prompt you typed: [session, ts, characters, or null if lengths aren't stored]
        "prompts": sorted(([session[k], ts, n] for k, ts, n in t.prompts if k in session), key=lambda r: r[:2]),
        # tool calls by session, day, model (-1 unknown) and account: [session, day, model, account, calls, calls that change a file]
        "session_calls": [[session[k], day[d], m, account.get(a, -1), *n] for (k, d, m, a), n in t.session_work.items() if k in session and d in day],
        # sessions that changed sign-in on the way: [session, from_ts, account]; the others keep sessions[].acct
        "account_changes": [[session[k], round(at or 0), account.get(who.canon(a), -1)] for k, seen in who.seen.items() if len(seen) > 1 and k in session for at, a in seen],
        # stretches an agent worked with no prompt from you, 2 minutes or more: [session, start_ts, seconds]
        "unattended": [[session[tool, sid], round(start), round(secs)] for secs, start, tool, sid in insights.activity(con)[1] if secs >= SHORTEST_RUN],
        "accounts": people,
        "what_if": what_if(pricer, [p["key"] for p in prices if p["key"]]),
        "game": _game(),
        "runs": _runs(con, index), "coverage": _coverage(con, t, tool_ids),
        "sources": [vars(d) for d in (detections or [])],
        "pricing": {"status": pricer.status if pricer else {}, "unpriced": [[m, n] for m, n in (unpriced or {}).items()],
                    "models": prices, "endpoints": cfg.get("pricing.endpoints"), "overrides": cfg.get("pricing.overrides")},
        "privacy": cfg.get("privacy"), "share": cfg.get("share"), "account": cfg.get("account"),
        "sync": {k: v for k, v in (cfg.get("sync") or {}).items() if k != "cursor"},
        "storage": _storage(cfg),
    }
