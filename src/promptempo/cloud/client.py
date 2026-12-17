"""Talking to the Promptempo site: signing in, and sending usage to a company workspace.

Nothing here runs on its own until you say so. `pt login` opens a browser tab, you sign in there and
confirm a code, and this computer's public key is added to your account. From then on requests are signed
with that key, so no password or token is kept on this computer. Protocol: docs/protocol.md.

  - Nothing is sent while Promptempo is offline, which is how it starts.
  - What's sent holds no prompt, reply, title, project, path, account or key of an AI tool. build_days() makes everything a
    company gets, and share/profile.py everything that's published.
  - Only sessions of accounts you marked for work go to a company, and only after you agreed to its rules.
  - Each signed request is also written to sent.jsonl in the data folder, and `pt privacy log -v` shows the last ones. Of
    an encrypted one it shows what was inside.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import time
import urllib.parse

from .. import accounts, brand, net, paths
from ..analysis.insights import EDITS
from ..analysis.periods import LOCAL_DAY
from ..config import Config
from ..db import connect
from ..share import keys
from ..share.public import model_ids
from ..text import plain
from . import vault

CLIENT, KEY = "promptempo-cli", "leaderboard"
KINDS = ["laptop", "desktop", "server", "work", "other"]      # what signing in says about this computer, next to its key
GRANT = "urn:ietf:params:oauth:grant-type:device_code"
LOG_LIMIT = 4_000_000

# from the least shown to the most, in the same order as on the site
COMPARE = {"team": "only team totals are shown; nobody, admins included, sees one person's numbers",
           "anonymous": "a ranking without names; each person sees which row is theirs",
           "sealed": "encrypted on your computer; only admins and execs with a key can open it, and they see each person by name",
           "named": "admins and execs see each person by name; everyone else sees team totals",
           "open": "everyone in the company sees everyone by name"}
DETAIL = {"totals": "one total per day", "tools": "a total per day for each AI tool and model",
          "work": "a total per day for each AI tool and model, plus how many edits agents made and how long they ran"}
TEAM = {"off": "nothing about each other", "totals": "each other's name, API value and prompts", "tools": "each other's name, API value and prompts, main tool and model"}

class CloudError(ValueError):
    pass


# ---- http ---------------------------------------------------------------------------

def _tidy(v):
    """An answer with every text in it made safe to show in a terminal."""
    if isinstance(v, dict):
        return {plain(k): _tidy(x) for k, x in v.items()}
    return [_tidy(x) for x in v] if isinstance(v, list) else plain(v) if isinstance(v, str) else v


def _check(server: str) -> None:
    if not server:
        raise CloudError("no server set. Sign in with `pt login --server https://...`")
    try:
        net.check_url(server)
    except net.NetError as e:
        raise CloudError(f"can't use {server}: {e}") from None


def site_name(server: str) -> str:
    """Goes into everything that's signed, so one site can't pass a request on to another."""
    _check(server)
    return net.origin(server)


def _open(server: str, path: str, body: dict | None, token: str | None = None, timeout: float = 20) -> tuple[int, dict]:
    _check(server)
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    try:
        got = net.fetch(server.rstrip("/") + path, None if body is None else json.dumps(body).encode(), headers, timeout)
    except net.NetError as e:
        raise CloudError(f"can't reach {server}: {e}") from e
    try:
        r = _tidy(json.loads(got.body or b"{}"))
    except (ValueError, RecursionError):
        r = None
    if isinstance(r, dict):
        return got.status, r
    if got.status == 200:
        raise CloudError(f"{server} didn't answer like a Promptempo site")
    return got.status, {"error": f"HTTP {got.status}"}


def _why(r: dict, code: int, otherwise: str) -> str:
    text = next((r[k] for k in ("error_description", "message", "error") if isinstance(r.get(k), str) and r[k]), "")
    return text[:500] or f"{otherwise} (HTTP {code})"


def call(server: str, path: str, doc: dict, token: str | None = None, timeout: float = 20, shown: dict | None = None) -> dict:
    """Send a signed document and return the answer. What was sent is also kept in a log on this computer
    (`pt privacy log`); `shown` is what the log says in place of something encrypted."""
    _check(server)
    code, r = None, {}
    try:
        code, r = _open(server, "/api/v1" + path, doc, token, timeout)
    finally:
        _remember(server, path, shown or doc, code)         # also without an answer: it may have arrived
    if code != 200:
        raise CloudError(r.get("error") if isinstance(r.get("error"), str) else _why(r, code, "the server said no"))
    return r


def send(cfg: Config, what: str, path: str, kind: str, server: str | None = None, token: str | None = None, timeout: float = 20,
         employee: dict | None = None, days: list | None = None, also: dict | None = None, **fields) -> dict:
    """Sign and send a request. With an employee key, adds proof of it and locks `days` (and `also`) before they leave."""
    cfg.allow(what)
    now, shown = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), None
    if days is not None:
        shown = {**fields, "encrypted": bool(employee), "days": days, **(also or {})}
        if not employee:
            fields["days"] = days
    if employee:
        device = keys.load_or_create(KEY)[1]["public_key"]
        fields["proof"] = vault.proof(employee, device, now)
        if days is not None:
            fields["sealed"] = [vault.lock_day(employee, device, now, d, [r for r in days if r["day"] == d], also) for d in sorted({r["day"] for r in days})]
    server = server or server_of(cfg)
    doc = keys.sign({"kind": f"promptempo.{kind}", "v": 1, "to": site_name(server), "issued": now, **fields}, KEY)
    return call(server, path, doc, token, timeout, shown)


def server_of(cfg: Config) -> str:
    return cfg.get("account.server") or cfg.get("share.endpoint") or ""


def site(cfg: Config) -> str | None:
    """Where signing in goes when nobody names a server."""
    return server_of(cfg) or brand.CLOUD


# ---- what was sent ---------------------------------------------------------------------

def log_path():
    return paths.data_dir() / "sent.jsonl"


def _remember(server, path, doc, code):
    """Your own copy of what was sent. It holds no more than that, and only you can read it."""
    p = log_path()
    line = json.dumps({"at": dt.datetime.now().isoformat(timespec="seconds"), "server": server, "path": path, "status": code,
                       "sent": {k: v for k, v in doc.items() if k not in ("signature", "proof")}}, ensure_ascii=False)
    if p.exists() and p.stat().st_size + len(line) > LOG_LIMIT:
        kept = p.read_text(encoding="utf-8").splitlines()
        paths.write_private(p, "\n".join(kept[len(kept) // 2:]) + "\n")
    paths.append_private(p, line)


def sent(n: int = 20) -> list[dict]:
    p = log_path()
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()[-n:]] if p.exists() else []


# ---- signing in ------------------------------------------------------------------------------

def login(cfg: Config, server: str, kind: str = "laptop", on_code=None, poll_timeout: float = 600) -> dict:
    """Ask for a code, have the person approve it in a browser, then add this computer's key to their account.
    on_code(code, url) shows the code and opens the page."""
    cfg.allow("login")
    server = server.rstrip("/")
    code, r = _open(server, "/api/auth/device/code", {"client_id": CLIENT})
    link, user_code = r.get("verification_uri_complete") or r.get("verification_uri"), r.get("user_code")
    if code != 200 or not all(isinstance(x, str) and x for x in (r.get("device_code"), link, user_code)):
        raise CloudError(_why(r, code, "that server can't sign you in"))
    if urllib.parse.urlsplit(link)[:2] != urllib.parse.urlsplit(server)[:2]:
        raise CloudError("the server tried to open a page on another site, so nothing was opened")
    if on_code:
        on_code(f"{user_code[:4]}-{user_code[4:]}", link)
    number = lambda k, usual: r[k] if isinstance(r.get(k), (int, float)) else usual
    wait, until = min(60, max(1, number("interval", 3))), time.time() + min(poll_timeout, number("expires_in", 600))
    while time.time() < until:
        time.sleep(wait)
        code, t = _open(server, "/api/auth/device/token", {"grant_type": GRANT, "device_code": r["device_code"], "client_id": CLIENT})
        if code == 200 and t.get("access_token"):
            got = send(cfg, "login", "/devices", "device", server, t["access_token"], type=kind)     # trades the one-time token for our key
            for k, v in (("account.mode", "cloud"), ("account.server", server), ("account.since", time.time()), ("share.endpoint", server)):
                cfg.set(k, v)
            cfg.save()
            return got
        err = t.get("error")
        if err == "slow_down":
            wait += 5
        elif err == "access_denied":
            raise CloudError("you said no in the browser, so this computer wasn't connected")
        elif err == "expired_token":
            break
        elif err != "authorization_pending":
            raise CloudError(f"sign-in failed: {_why(t, code, 'no reason given')}")
    raise CloudError("that took too long, so sign in again")


def clean_code(text: str) -> str:
    """A computer's code however it was typed -> XXXX-XXXX-XXXX-XXXX."""
    c = re.sub(r"[^A-Z2-7]", "", text.upper().removeprefix("PT-"))
    return "-".join(c[i:i + 4] for i in range(0, len(c), 4))


def devices(cfg: Config) -> list[dict]:
    """The computers on the account: kind, code, added, approved, and which one is this."""
    return send(cfg, "login", "/devices/list", "device.list")["devices"]


def approve(cfg: Config, code: str) -> None:
    """Let another computer of yours in. Only a computer that is in already can do this."""
    send(cfg, "login", "/devices/approve", "device.approve", code=clean_code(code))


def logout(cfg: Config) -> None:
    """Disconnect this computer. Its numbers leave your public profile."""
    if cfg.get("account.mode") == "cloud":
        send(cfg, "logout", "/devices/remove", "device.remove")
    for k, v in (("account.mode", "local"), ("account.since", None), ("account.org", None), ("share.published", None),
                 ("share.auto_publish", False), ("sync.enabled", False), ("sync.cursor", None)):
        cfg.set(k, v)
    cfg.save()


def status(cfg: Config) -> dict:
    org = cfg.get("account.org")
    return {"mode": cfg.get("account.mode"), "server": server_of(cfg) or None, "site": site(cfg), "signed_in": cfg.get("account.mode") == "cloud", "org": org,
            "company_key": bool(org and vault.employee_key(org["id"])), "sync": dict(cfg.get("sync") or {}),
            "published": (cfg.get("share.published") or {}).get("url"), "key": keys.load_or_create(KEY)[1]["fingerprint"]}


# ---- company workspaces --------------------------------------------------------------------------

def _company(cfg: Config, do: str, employee: dict | None = None, **fields) -> dict:
    return send(cfg, "company", "/company", "company", do=do, employee=employee, **fields)


def _ticket(text: str) -> dict:
    """An invite link, or an employee key, as the fields that go with a request."""
    if vault.is_key(text):
        key = vault.parse_key(text)
        return {"employee": key, "company": key["company"]}
    m = re.search(r"([\w-]{16,40})$", text.strip().rstrip("/"))
    if not m:
        raise CloudError("that doesn't look like an invite link or a company key")
    return {"code": m.group(1)}


def _workspace(org, key: dict | None = None) -> dict:
    """A workspace as the server describes it, if it makes sense. With an employee key it has to be the company that
    made the key, and encrypted: a server mustn't be able to talk anybody into sending readable numbers."""
    try:
        p = org["policy"]
        ok = (re.fullmatch(r"[\w-]{8,40}", org["id"]) and isinstance(org["name"], str) and isinstance(org["version"], int)
              and p["compare"] in COMPARE and p["detail"] in DETAIL and p.get("team", "off") in TEAM
              and 0 < int(p["keep_days"]) <= 36_500 and 0 <= float(p.get("push_hours") or 0) <= 24 * 366)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        ok = False
    if not ok:
        raise CloudError("the server described a company workspace in a way this version doesn't understand. Check for a newer version: pt update")
    if key and (org["id"] != key["company"] or p["compare"] != "sealed"):
        raise CloudError("that key is for an encrypted workspace, but the server offers something else, so nothing was sent. Check with your company")
    return org


def look(cfg: Config, ticket: str) -> dict:
    """The name and rules of a company workspace, before joining."""
    t = _ticket(ticket)
    return _workspace(_company(cfg, "look", **t), t.get("employee"))


def _listed(r: dict) -> list[dict]:
    return [_workspace(c) for c in r.get("companies") or []]


def _keep(cfg: Config, r: dict, cid: str | None) -> dict | None:
    """Remember the workspace as the server describes it now. What was agreed to on this computer stays separate."""
    found = _listed(r)
    org = next((c for c in found if c["id"] == cid), None)
    if org is None and cid is None and len(found) == 1:
        org = found[0]                              # joined in the browser; still has to be agreed to here
    was = cfg.get("account.org") or {}
    cfg.set("account.org", org and {**org, "agreed": was.get("agreed") if was.get("id") == org["id"] else None})
    cfg.save()
    return cfg.get("account.org")


def _agree(cfg: Config, org: dict | None, seen: dict) -> dict:
    """Keep what the person read and said yes to, which isn't always what the server says a moment later."""
    if org is None:
        raise CloudError("the server doesn't list that workspace for you")
    org = {**org, "agreed": {"version": seen["version"], "policy": seen["policy"]}}
    cfg.set("account.org", org)
    cfg.save()
    return org


def join_org(cfg: Config, ticket: str, name: str, seen: dict) -> dict:
    """Join, agreeing to exactly the rules in `seen` (what look() returned)."""
    t = _ticket(ticket)
    _workspace(seen, t.get("employee"))
    r = _company(cfg, "join", name=name, version=seen["version"], **t)
    if t.get("employee"):
        vault.keep_employee_key(t["employee"])
    return _agree(cfg, _keep(cfg, r, seen["id"]), seen)


def workspaces(cfg: Config) -> list[dict]:
    return _listed(_company(cfg, "list"))


def use_org(cfg: Config, cid: str) -> dict | None:
    cfg.set("account.org", None)
    return _keep(cfg, {"companies": workspaces(cfg)}, cid)


def refresh_org(cfg: Config) -> dict | None:
    return _keep(cfg, {"companies": workspaces(cfg)}, (cfg.get("account.org") or {}).get("id"))


def accept_org(cfg: Config, org: dict) -> dict:
    return _agree(cfg, _keep(cfg, _company(cfg, "accept", company=org["id"], version=org["version"]), org["id"]), org)


def leave_org(cfg: Config) -> None:
    org = cfg.get("account.org")
    if org:
        _company(cfg, "leave", company=org["id"])
        vault.forget(org["id"])
    for k, v in (("account.org", None), ("sync.enabled", False), ("sync.cursor", None)):
        cfg.set(k, v)
    cfg.save()


def looser(old: dict, new: dict) -> bool:
    """Does the new policy show, keep or collect more than the old one?"""
    show, detail, team, often = list(COMPARE), list(DETAIL), list(TEAM), lambda p: 24 / p["push_hours"] if p.get("push_hours") else 0
    if old["compare"] == "sealed" != new["compare"]:
        return True                 # whoever may see less now, the site itself could read it
    return (team.index(new.get("team", "off")) > team.index(old.get("team", "off")) or show.index(new["compare"]) > show.index(old["compare"]) or detail.index(new["detail"]) > detail.index(old["detail"])
            or new["keep_days"] > old["keep_days"] or often(new) > often(old))


def needs_reading(org: dict) -> bool:
    """Did the rules change for the worse since this person agreed? Whatever version the server says they are."""
    was = org.get("agreed")
    return not was or looser(was["policy"], org["policy"])


# ---- sending usage ------------------------------------------------------------------------------------

def build_days(con, cfg: Config, org: dict, since_run: int = -1) -> tuple[list[dict], int]:
    """(rows, last collection covered): one row per day, tool and model, only from accounts marked for
    work, and only for days that changed since `since_run`.

    This is all a company gets about your usage: the day, the tool, the model ("Other" if it isn't publicly known), API value,
    tokens, and how many responses, prompts and tool calls. With detail "work" also how many edits agents made and for how
    many minutes agents were active; with "totals" no tool or model. No time of day, prompt, title, project, path, computer
    or account. An employer could still see on which days somebody worked with AI. So joining shows the rules first, nothing is
    sent before you agree on this computer, and `pt sync --dry-run` prints the rows. `pt org leave` ends it."""
    policy = org["policy"]
    con = accounts.scoped(con, cfg, "sync")
    until = con.execute("SELECT coalesce(max(id),0) FROM runs WHERE finished IS NOT NULL").fetchone()[0]
    oldest = (dt.date.today() - dt.timedelta(days=policy["keep_days"] - 1)).isoformat()
    touched = {r[0] for r in con.execute(
        f"SELECT DISTINCT {LOCAL_DAY} FROM usage WHERE last_run>?1 UNION SELECT DISTINCT {LOCAL_DAY} FROM msgs WHERE first_run>?1 "
        f"UNION SELECT DISTINCT {LOCAL_DAY} FROM toolcalls WHERE first_run>?1", (since_run,)) if r[0] and r[0] >= oldest}
    public = model_ids([m for (m,) in con.execute("SELECT DISTINCT model FROM usage WHERE model IS NOT NULL")], cfg)
    work, rows = policy["detail"] == "work", {}
    blank = {"cost": 0.0, "responses": 0, "prompts": 0, "calls": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0, **({"edits": 0, "minutes": 0} if work else {})}

    def add(d, tool, model, **values):
        if d not in touched:
            return
        key = (d, "", "") if policy["detail"] == "totals" else (d, tool, model)
        r = rows.setdefault(key, {"day": d, "tool": key[1], "model": key[2], **blank})
        for k, v in values.items():
            r[k] += v or 0

    for d, tool, model, cost, n, i, o, cr, cw in con.execute(
            f"SELECT {LOCAL_DAY}, tool, model, sum(cost), count(*), sum(inp), sum(out), sum(cread), sum(cw5+cw1) FROM usage GROUP BY 1,2,3"):
        add(d, tool, public.get(model, "Other"), cost=cost, responses=n, input=i, output=o, cache_read=cr, cache_write=cw)
    for d, tool, n in con.execute(f"SELECT {LOCAL_DAY}, tool, count(*) FROM msgs WHERE role='user' GROUP BY 1,2"):
        add(d, tool, "", prompts=n)
    marks = ",".join("?" * len(EDITS))
    for d, tool, n, e in con.execute(f"SELECT {LOCAL_DAY}, tool, count(*), sum(lower(name) IN ({marks})) FROM toolcalls GROUP BY 1,2", sorted(EDITS)):
        add(d, tool, "", calls=n, **({"edits": e} if work else {}))
    if work:        # time is counted in five-minute steps in which an agent answered or used a tool
        for d, tool, n in con.execute(f"SELECT {LOCAL_DAY}, tool, count(DISTINCT sid || '|' || CAST(ts/300 AS INT)) FROM "
                                      "(SELECT ts, tool, sid FROM usage UNION ALL SELECT ts, tool, sid FROM toolcalls) GROUP BY 1,2"):
            add(d, tool, "", minutes=5 * n)
    for r in rows.values():
        r["cost"] = round(r["cost"], 4)
    return [rows[k] for k in sorted(rows)], until


def _scope(cfg: Config, org: dict) -> str:
    """Changes when the accounts that count for work do, the rules, or the key: then everything is sent afresh."""
    marks = sorted(k for k, v in accounts.settings(cfg).items() if v.get("sync") is True)
    rules = {k: org["policy"].get(k) for k in ("compare", "detail", "keep_days", "team")}
    return hashlib.sha256(json.dumps([org["id"], marks, rules, vault.trusted(org["id"])], sort_keys=True).encode()).hexdigest()[:12]


def sync(cfg: Config, dry_run: bool = False) -> dict:
    org = cfg.get("account.org")
    if not org:
        raise CloudError("you aren't in a company workspace. Join with `pt org join`")
    if not any(v.get("sync") is True for v in accounts.settings(cfg).values()):
        raise CloudError("no account is marked for work, so there's nothing to send. List them with `pt accounts`, then `pt accounts 1 --sync yes`")
    if not dry_run:
        org = refresh_org(cfg)
        if not org:
            raise CloudError("you aren't in that company workspace any more")
        if org["status"] != "active":
            raise CloudError(f"an admin of {org['name']} hasn't let you in yet")
    employee, sealed = vault.employee_key(org["id"]), org["policy"]["compare"] == "sealed"
    if employee and not sealed:             # never fall back to sending readable numbers because a server says so
        raise CloudError(f"{org['name']} says it isn't encrypted any more, but you have a key for it, so nothing was sent. "
                         "Check with your company. If it's right: `pt org forget-key`, then `pt org accept`")
    if sealed and not employee and not dry_run:
        raise CloudError(f"{org['name']} is encrypted, so you need a key from your company. Add it with `pt org join`")
    if not dry_run and needs_reading(org):
        raise CloudError(f"the rules of {org['name']} need your OK on this computer. Read them with `pt org`, then `pt org accept`")
    scope, was = _scope(cfg, org), cfg.get("sync.cursor")
    same = isinstance(was, dict) and was.get("scope") == scope
    con = connect()
    try:
        rows, until = build_days(con, cfg, org, was["run"] if same else -1)
    finally:
        con.close()
    days = sorted({r["day"] for r in rows})
    detail = {"company": org["name"], "days": len(days), "rows": len(rows), "from": days[0] if days else None, "to": days[-1] if days else None, "encrypted": sealed}
    if dry_run:
        return {"ok": True, "dry_run": True, "records": len(rows), "detail": detail, "rows": rows}
    # start over when the choice of accounts changed, so nothing from one that was taken out stays behind
    also = {"reader": vault.view_key()[1], "team": org["agreed"]["policy"].get("team", "off")} if employee else None
    parts = [set(days[i:i + 30]) for i in range(0, len(days), 30)] or ([] if same else [set()])
    for i, part in enumerate(parts):
        send(cfg, "company", "/usage", "usage", company=org["id"], policy=org["version"], replace=not same and i == 0, employee=employee,
             also=also, days=[r for r in rows if r["day"] in part], timeout=60)
    cfg.set("sync.cursor", {"scope": scope, "run": until})
    cfg.set("sync.last", dt.datetime.now().isoformat(timespec="seconds"))
    cfg.save()
    return {"ok": True, "dry_run": False, "records": len(rows), "detail": detail}


def colleagues(cfg: Config, org: dict) -> dict:
    """What colleagues see of each other: download the newest list and open it here. {made, at, board}"""
    public, was = vault.trusted(org["id"]), vault.last_board(org["id"])
    if not public:
        raise CloudError("you need a key from your company first: pt org join")
    r = send(cfg, "company", "/vault", "vault", do="board", company=org["id"], reader=vault.view_key()[1])
    if not all(isinstance(r.get(k), str) for k in ("made", "blob", "wrapped")):
        raise CloudError("the server has no list for this computer")
    if was and r["made"] < was["made"]:
        raise CloudError(f"the server sent an older list than the one from {was['made'][:10]} that you already have, so it was ignored")
    vault.keep_board(org["id"], r["made"], dt.datetime.now().isoformat(timespec="seconds"), vault.open_board(public, org["id"], r["made"], r["blob"], r["wrapped"]))
    return vault.last_board(org["id"])


def auto(cfg: Config) -> dict | None:
    """Called after a scheduled collection. Sends only if this person turned it on, at the pace the company asks for."""
    org = cfg.get("account.org")
    if not cfg.get("sync.enabled") or not org:
        return None
    last, hours = cfg.get("sync.last"), org["policy"].get("push_hours") or 24
    if last and dt.datetime.now() - dt.datetime.fromisoformat(last) < dt.timedelta(hours=hours, minutes=-10):
        return None
    done, was = sync(cfg), vault.last_board(org["id"])
    if org["policy"].get("team", "off") != "off" and (not was or dt.datetime.now() - dt.datetime.fromisoformat(was["at"]) > dt.timedelta(days=7)):
        try:
            colleagues(cfg, org)
        except ValueError:          # none yet, or not for this computer: there's another try tomorrow
            pass
    return done
