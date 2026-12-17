"""What company admins and execs do on their own computer in an encrypted workspace: turn encryption on, hand
out employee keys, let other people look, open the numbers and compare. The server only sees locked data.

The names and teams an admin types in are locked with the company key before they're sent, so the server can't read them.
What's opened is shown and not written to disk, unless the admin saves it to a file."""
from __future__ import annotations

import collections
import datetime as dt
import json
import statistics
from pathlib import Path

from ..config import Config
from ..text import plain
from . import vault
from .client import TEAM, CloudError, refresh_org, send

COUNTS = ("responses", "prompts", "calls", "input", "output", "cache_read", "cache_write", "edits", "minutes")
MIN_GROUP = 5        # the same as on the site


class NotTrusted(CloudError):
    """The server names a company key this computer hasn't agreed on. Compare the code with another admin."""
    def __init__(self, company: str, public: str, changed: bool):
        super().__init__("the company's encryption key " + ("changed" if changed else "hasn't been checked on this computer yet") + ": run `pt org admins`")
        self.company, self.public, self.changed = company, public, changed


def _ask(cfg: Config, org: dict, do: str, **fields) -> dict:
    return send(cfg, "company", "/vault", "vault", do=do, company=org["id"], timeout=60, **fields)


# ---- keys ---------------------------------------------------------------------------------

def lock(cfg: Config, org: dict, again=False) -> str:
    """Make the company key here and turn encryption on. Deletes what the server had. Returns the key's code."""
    private, public = vault.new_company_key()
    view = vault.view_key()[1]
    _ask(cfg, org, "lock", public=public, view=view, wrapped=vault.wrap(private, org["id"], view), again=again)
    vault.forget(org["id"])
    vault.trust(org["id"], public)
    refresh_org(cfg)
    return vault.code(public)


def status(cfg: Config, org: dict) -> dict:
    return _ask(cfg, org, "status")


def ask(cfg: Config, org: dict) -> dict:
    """Register this computer, so an admin who has access can let it in."""
    return _ask(cfg, org, "ask", view=vault.view_key()[1])


def open_key(org: dict, st: dict):
    """The company's private key, opened with this computer's view key."""
    known = vault.trusted(org["id"])
    if known != st["public"]:
        raise NotTrusted(org["id"], st["public"], known is not None)
    if not (st.get("me") or {}).get("wrapped"):
        raise CloudError("this computer can't open the numbers yet: run `pt org admins`, then ask an admin who can to let it in")
    return vault.unwrap(st["me"]["wrapped"], org["id"], st["public"])


def labels(org: dict, st: dict, private) -> list[dict]:
    """Employee keys with name and team opened. `name` is None for a key no admin made."""
    return [{**k, **(vault.open_label(private, org["id"], k["public"], k["label"]) or {"name": None, "team": ""})} for k in st["keys"]]


def grant(cfg: Config, org: dict, st: dict, view_public: str) -> None:
    private = open_key(org, st)
    _ask(cfg, org, "grant", view=view_public, wrapped=vault.wrap(private, org["id"], view_public))


def issue(cfg: Config, org: dict, people: list[tuple[str, str]]) -> list[tuple[str, str, str]]:
    """[(name, team)] -> [(name, team, key to hand over)]. The keys aren't kept anywhere: a lost one is turned
    off and replaced."""
    st = status(cfg, org)
    private = open_key(org, st)
    taken = {k["name"].lower() for k in labels(org, st, private) if k["name"] and not k["revoked"]}
    made = []
    for name, team in people:
        name, team = " ".join(name.split()), " ".join(team.split())
        if not 2 <= len(name) <= 60 or len(team) > 40:
            raise CloudError("a name needs 2 to 60 characters, and a team up to 40")
        if name.lower() in taken:
            raise CloudError(f"{name} already has a key. Turn it off first with `pt org revoke \"{name}\"`")
        taken.add(name.lower())
        made.append((name, team, *vault.new_employee_key(org["id"], st["public"])))
    for i in range(0, len(made), 200):
        _ask(cfg, org, "issue", keys=[{"public": pub, "label": vault.lock_label(private, org["id"], pub, name, team)} for name, team, _, pub in made[i:i + 200]])
    return [(name, team, key) for name, team, key, _ in made]


def _find(org, st, private, who: str) -> list[dict]:
    hit = [k for k in labels(org, st, private) if not k["revoked"] and (k["name"] or "").lower() == who.strip().lower()]
    if not hit:
        raise CloudError(f"no working key for {who}")
    return hit


def revoke(cfg: Config, org: dict, who: str) -> str:
    st = status(cfg, org)
    hit = _find(org, st, open_key(org, st), who)
    for k in hit:
        _ask(cfg, org, "revoke", key=k["public"])
    return hit[0]["name"]


def set_team(cfg: Config, org: dict, who: str, team: str) -> None:
    st = status(cfg, org)
    private = open_key(org, st)
    for k in _find(org, st, private, who):
        _ask(cfg, org, "label", key=k["public"], label=vault.lock_label(private, org["id"], k["public"], k["name"], " ".join(team.split())[:40]))


# ---- opening the numbers -----------------------------------------------------------------

def open_rows(cfg: Config, org: dict, days: int) -> dict:
    """Download the locked days for this period and the one before it, and open them here."""
    def download():
        after = 0
        while after is not None:
            r = _ask(cfg, org, "open", since=(dt.date.today() - dt.timedelta(days=2 * days - 1)).isoformat(), after=after)
            yield from r["rows"]
            if r["next"] is not None and not r["next"] > after:
                raise CloudError("the server sent the same numbers twice, so nothing was opened")
            after = r["next"]
    return _opened(org, status(cfg, org), download(), days, dt.date.today())


def open_file(path: str, days: int) -> dict:
    """The same from a file downloaded on the site, without using the network at all."""
    try:
        with open(Path(path).expanduser(), encoding="utf-8") as f:
            top = json.loads(f.readline())
            if top["promptempo"] != "locked numbers":
                raise KeyError("promptempo")
            if days > top["days"]:
                raise CloudError(f"that file goes back {top['days']} days. Download a year on the site, or use --days {top['days']}")
            view = vault.view_key()[1]
            st = {**top, "me": next((a for a in top["admins"] if a["public"] == view), None)}
            return _opened(top["company"], st, map(json.loads, f), days, dt.date.fromisoformat(top["made"]))
    except OSError as e:
        raise CloudError(f"can't read {path}: {e.strerror}") from e
    except (KeyError, TypeError, AttributeError, json.JSONDecodeError, UnicodeDecodeError) as e:
        raise CloudError(f"{path} isn't a complete file from the company page on the site") from e


def _clean_day(doc: dict) -> dict:
    """What an employee's app sent for a day, with nothing in it but the fields we know. The day is the one that was
    signed and checked, and who it's from is added later, so a row can't claim to be somebody else's."""
    def amount(v, most):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= most:
            raise ValueError("not an amount")
        return v

    rows, text = doc["rows"], lambda v: plain(v)[:80] if isinstance(v, str) else ""
    if not isinstance(rows, list) or len(rows) > 5000 or not all(isinstance(doc[k], str) for k in ("device", "issued")):
        raise ValueError("not a day")
    return {"device": doc["device"], "issued": doc["issued"], "day": doc["day"],
            "reader": doc.get("reader") if vault.is_public(doc.get("reader")) else None, "team": doc["team"] if doc.get("team") in list(TEAM) else "off",
            "rows": [{"day": doc["day"], "tool": text(r.get("tool")), "model": text(r.get("model")), "cost": float(amount(r.get("cost", 0), 1e7)),
                      **{c: int(amount(r[c], 1e13)) for c in COUNTS if c in r}} for r in rows]}


def _opened(org: dict, st: dict, locked, days: int, today: dt.date) -> dict:
    """Open locked days. Those that aren't signed by a key an admin made are counted in `refused` and left out."""
    private, since = open_key(org, st), (today - dt.timedelta(days=2 * days - 1)).isoformat()
    real = {k["public"]: k for k in labels(org, st, private) if k["name"]}
    newest, refused = {}, 0
    for row in locked:
        try:
            if row["day"] < since:
                continue
            if row["key"] not in real:
                raise vault.VaultError("no admin made that key")
            doc = _clean_day(vault.open_day(private, org["id"], row["key"], row["day"], row["blob"]))
        except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
            refused += 1
            continue
        k = (row["key"], doc["device"], doc["day"])         # what's inside counts, so a repeated row adds nothing
        if k not in newest or doc["issued"] > newest[k]["issued"]:
            newest[k] = doc
    ids, latest = {pub: i for i, pub in enumerate(real)}, {}
    for (key, device, _), doc in newest.items():
        if doc["issued"] >= latest.get((key, device), doc)["issued"]:
            latest[key, device] = doc
    show = {}                       # per person: their computers that can read, and the least they agreed to show on any of them
    for (key, _), doc in latest.items():
        if not real[key]["revoked"] and doc["reader"]:
            x = show.setdefault(ids[key], {"readers": [], "team": "tools"})
            x["readers"].append(doc["reader"])
            x["team"] = min(x["team"], doc["team"], key=list(TEAM).index)
    return {"show": show, "company": org["name"], "days": days, "since": (today - dt.timedelta(days=days - 1)).isoformat(), "to": today.isoformat(), "work": org["policy"]["detail"] == "work",
            "members": st["members"], "refused": refused,
            "people": [{"id": ids[p], "name": k["name"], "team": k["team"], "used": bool(k["used_by"]), "off": bool(k["revoked"])} for p, k in real.items()],
            "rows": [{**r, "p": ids[key]} for (key, _, _), doc in newest.items() for r in doc["rows"]]}


def team_list(data: dict, level: str) -> dict:
    """What colleagues would see of each other. Only people whose own app said they agreed to that much, whatever the server says."""
    rows = []
    for p in data["people"]:
        f = fold(data, lambda i, me=p["id"]: i == me)
        if f["people"] and not p["off"] and list(TEAM).index(data["show"].get(p["id"], {}).get("team", "off")) >= list(TEAM).index(level):
            rows.append({"name": p["name"], "cost": f["cost"], "prompts": f["prompts"], **({"tool": f["tools"][0][0] if f["tools"] else "", "model": f["models"][0][0] if f["models"] else ""} if level == "tools" else {})})
    return {"company": data["company"], "since": data["since"], "to": data["to"], "level": level, "people": sorted(rows, key=lambda r: -r["cost"])}


def send_team(cfg: Config, org: dict, data: dict, board: dict) -> int:
    """Lock the list for everybody who sends numbers and hasn't had their key turned off. Returns for how many computers."""
    readers = sorted({r for x in data["show"].values() for r in x["readers"]})
    if not readers or not board["people"]:
        raise CloudError("nobody has sent numbers under the new rules yet. Once people have accepted them and run `pt sync`, try again")
    made = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    _ask(cfg, org, "team", made=made, level=board["level"], **vault.lock_board(open_key(org, status(cfg, org)), org["id"], made, board, readers))
    return len(readers)


def board_numbers(data: dict, board: dict) -> dict:
    """What would go on the public company leaderboard: averages over everyone, and the total only if the owner chose that."""
    t = fold(data, lambda _: True)
    if t["people"] < MIN_GROUP:
        raise CloudError(f"it takes at least {MIN_GROUP} people with numbers in the last 30 days, so nobody can be picked out. There are {t['people']}")
    return {"name": board["name"], "show": board["show"], "each": round(t["cost"] / t["people"], 2), "prompts": round(t["prompts"] / t["people"], 1),
            **({"total": t["cost"], "people": t["people"]} if board["show"] == "total" else {})}


def share(cfg: Config, org: dict, numbers: dict) -> None:
    _ask(cfg, org, "share", **numbers)


def fold(data: dict, test) -> dict:
    """Totals for the rows of some people, over the period and the one before it."""
    o = {"cost": 0.0, "prior": 0.0, **dict.fromkeys(COUNTS, 0)}
    days, tools, models, daily = collections.defaultdict(set), collections.Counter(), collections.Counter(), collections.Counter()
    for r in data["rows"]:
        if not test(r["p"]):
            continue
        if r["day"] < data["since"]:
            o["prior"] += r["cost"]
            continue
        o["cost"] += r["cost"]
        days[r["p"]].add(r["day"])
        daily[r["day"]] += r["cost"]
        tools[r["tool"]] += r["cost"]
        models[r["model"]] += r["cost"]
        for c in COUNTS:
            o[c] += r.get(c, 0)
    read, by = o["input"] + o["cache_read"] + o["cache_write"], lambda c: [(k, round(v, 2)) for k, v in c.most_common() if k and v]
    return {"cost": round(o["cost"], 2), "prior": round(o["prior"], 2), "prompts": o["prompts"], "calls": o["calls"], "people": len(days),
            "days": round(statistics.median(len(d) for d in days.values())) if days else 0, "per_prompt": round(o["cost"] / o["prompts"], 2) if o["prompts"] else None,
            "cache": round(o["cache_read"] / read, 4) if read else None, "edits": o["edits"], "hours": round(o["minutes"] / 60, 1),
            "per_edit": round(o["cost"] / o["edits"], 2) if o["edits"] else None, "tools": by(tools), "models": by(models), "daily": sorted((d, round(v, 2)) for d, v in daily.items())}


def report(data: dict) -> dict:
    """The company, its teams and its people, and what stands out."""
    people = sorted(({**p, **fold(data, lambda i, me=p["id"]: i == me), "used": p["used"]} for p in data["people"] if not p["off"]), key=lambda p: -p["cost"])
    for p in people:
        p["seen"] = p.pop("people") > 0
    teams = []
    for t in sorted({p["team"] for p in data["people"] if p["team"]}):
        ids = {p["id"] for p in data["people"] if p["team"] == t}
        teams.append({"team": t, "size": len(ids), **fold(data, ids.__contains__)})
    return {**{k: v for k, v in data.items() if k not in ("rows", "show")}, "total": fold(data, lambda _: True), "people": people, "teams": teams, "signals": signals(people, data["days"])}


def signals(people: list[dict], days: int) -> list[dict]:
    """Differences worth a question. Each says what was measured, not what it means about the person."""
    seen, out = [p for p in people if p["seen"]], []
    mid = lambda k: statistics.median([p[k] for p in seen if p[k] is not None] or [0])
    per, cache = mid("per_prompt"), mid("cache")
    for p in seen:
        if p["cache"] is not None and p["prompts"] >= 20 and p["cache"] < cache - 0.2:
            out.append({"who": p["name"], "id": "cache", "title": "little of the context is reused", "why": f"Cache hits are {p['cache']:.0%}, the company median is {cache:.0%}. "
                        "Long breaks or restarting sessions often cause this, and it makes the same work cost more"})
        elif p["per_prompt"] and p["prompts"] >= 20 and p["per_prompt"] > 2 * per:
            out.append({"who": p["name"], "id": "cost", "title": "costs more per prompt than most", "why": f"${p['per_prompt']:,.2f} a prompt, the median is ${per:,.2f}. "
                        "Often long unattended runs or a bigger model, which may be exactly right for the work"})
        if p["prior"] and p["cost"] > 1.8 * p["prior"] and p["cost"] - p["prior"] > 50:
            out.append({"who": p["name"], "id": "up", "title": "spend jumped", "why": f"${p['cost']:,.0f}, up from ${p['prior']:,.0f} in the {days} days before"})
        elif p["prior"] > 20 and p["cost"] < 0.6 * p["prior"]:
            out.append({"who": p["name"], "id": "down", "title": "using it less", "why": f"${p['cost']:,.0f}, down from ${p['prior']:,.0f}"})
    out += [{"who": p["name"], "id": "idle", "title": "nothing sent yet", "why": "Has a key" + (" and joined" if p["used"] else " and hasn't used it")} for p in people if not p["seen"]]
    return out


def side(data: dict, who: str) -> dict:
    """One side of a comparison: a person, a team, or everyone. Groups are averages per active person."""
    w = who.strip().lower()
    if w in ("everyone", "all"):
        name, ids = "Everyone", {p["id"] for p in data["people"]}
    else:
        found = [p for p in data["people"] if p["name"].lower() == w]
        ids = {p["id"] for p in found} or {p["id"] for p in data["people"] if p["team"].lower() == w}
        if not ids:
            raise CloudError(f"no person or team called {who}")
        name = found[0]["name"] if found else next(p["team"] for p in data["people"] if p["team"].lower() == w)
    f = fold(data, ids.__contains__)
    n = max(1, f["people"])
    return {**f, "name": name, "group": len(ids) > 1, **{k: round(f[k] / n, 2) for k in ("cost", "prior", "prompts", "calls", "edits", "hours")}}
