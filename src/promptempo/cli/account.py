"""Who you are to the app, and whether it may go online: accounts, online, offline, login, logout, devices."""
from __future__ import annotations

import webbrowser

from .. import accounts, db
from ..collect import tool_names
from ..privacy import ONLINE
from ..text import compact, money
from .output import fail, out, safe, show_json, sure, table


# ---- the AI accounts you use ---------------------------------------------------------------

def _pick(rows: list[dict], which: str) -> list[dict]:
    """By its number in the list, its id or its name; failing that, by the start of its id."""
    want = which.lower()
    return [r for i, r in enumerate(rows, 1) if want in (str(i), r["id"].lower(), r["label"].lower())] or \
           [r for r in rows if r["id"].lower().startswith(want) or r["id"].split(":", 1)[1].startswith(want)]


def _change(a, cfg, rows: list[dict]) -> None:
    hit = _pick(rows, a.which)
    if len(hit) != 1:
        fail(f"{'more than one account matches' if hit else 'no account called'} {a.which}: use its number from `pt accounts`")
    me, change = hit[0], {}
    if a.name is not None:
        change["name"] = a.name or None
    if a.plan is not None:
        change["plan_usd_month"] = a.plan or None
    for k in ("share", "sync"):
        if getattr(a, k):
            change[k] = getattr(a, k) == "yes"
    if a.same_as:
        other = _pick(rows, a.same_as)
        if len(other) != 1 or other[0]["id"] == me["id"]:
            fail(f"can't merge with {a.same_as}")
        change["same_as"] = other[0]["id"]
        if not me["share"] or not me["sync"]:       # merging must never make something public
            accounts.update(cfg, other[0]["id"], **{k: False for k in ("share", "sync") if not me[k]})
    if not change:
        fail("nothing to change: add --name, --share no, --sync no, --plan 100 or --same-as N")
    accounts.update(cfg, me["id"], **change)
    cfg.save()


def cmd_accounts(a, cfg):
    """List the accounts found, or change what one is called and where it counts."""
    con = db.connect()
    rows = accounts.overview(con, cfg)
    if a.which:
        _change(a, cfg, rows)
        rows = accounts.overview(con, cfg)
    if a.json:
        show_json(rows)
        return
    names, plans = tool_names(), any(r["plan_usd_month"] for r in rows)
    yes = lambda on: "yes" if on else "[yellow]no[/]"
    synced = cfg.get("sync.enabled") or any(not r["sync"] for r in rows)
    tb = table(">", "account", "tools", ">sessions", ">tokens", ">API value", *([">30 days", ">plan"] if plans else []), "shared", *(["synced"] if synced else []), padding=(0, 1, 0, 0))
    for c in tb.columns:
        c.overflow = "fold"
    for i, r in enumerate(rows, 1):
        tb.add_row(str(i), safe(r["label"]), ", ".join(names.get(t, safe(t)) for t in r["tools"]), f"{r['sessions']:,}", compact(r["tokens"]), money(r["cost"]),
                   *([money(r["cost_30d"]), money(r["plan_usd_month"]) if r["plan_usd_month"] else "[dim]–[/]"] if plans else []),
                   yes(r["share"]), *([yes(r["sync"])] if synced else []))
    out.print(tb)
    if any(not r["share"] for r in rows) and any(r["share"] and r["id"].startswith("none:") for r in rows):
        out.print("[yellow]Some sessions have no account on record and still count when you share.[/] Leave them out the same way: pt accounts N --share no")
    if not a.which:
        out.print("[dim]name one: pt accounts 1 --name Work    leave one out of leaderboards and cards: pt accounts 1 --share no[/]")


# ---- going online --------------------------------------------------------------------------

def go_online(cfg, yes: bool = False) -> bool:
    """Ask before the first time anything may use the network."""
    if not cfg.get("privacy.offline"):
        return True
    if cfg.locked("privacy.offline"):
        fail(f"{cfg.managed.get('company') or 'your company'} keeps Promptempo offline on this computer")
    lists = [e["url"] for e in cfg.get("pricing.endpoints") or [] if e.get("url") and e.get("enabled", True)]
    out.print("Promptempo is offline. If you go online:")
    for when, what in ONLINE.items():
        if when.startswith("only") or lists:
            out.print(f"  {when:<24} {what}" + ("" if when.startswith("only") else f" from {', '.join(map(safe, lists))}"))
    out.print("Your usage is never sent by itself.")
    if not sure("Go online?", yes):
        out.print("still offline")
        return False
    cfg.set("privacy.offline", False)
    cfg.save()
    out.print("online. Go back with `pt offline`")
    return True


def cmd_online(a, cfg):
    if not cfg.get("privacy.offline"):
        out.print("already online. Go back with `pt offline`")
    else:
        go_online(cfg, a.yes)


def cmd_offline(a, cfg):
    cfg.set("privacy.offline", True)
    cfg.save()
    out.print("offline. Nothing goes in or out. Everything on this computer keeps working")
    if cfg.get("account.mode") == "cloud":
        out.print("[dim]What you published stays up. Take it down first with `pt unpublish`, if you want to[/]")


# ---- signing in ----------------------------------------------------------------------------

def cmd_login(a, cfg):
    from ..cloud import client
    server = a.server or client.site(cfg)
    if not server:
        fail("there's no public Promptempo site yet. Name yours: pt login --server https://...")
    if not go_online(cfg):
        return

    def show(code, link):
        out.print(f"Your code is [bold]{safe(code)}[/]\nSign in and confirm it at {safe(link)}")
        opened = not a.no_open and webbrowser.open_new_tab(link)
        out.print(f"[dim]{'opened in your browser' if opened else 'open that link in any browser'}. Waiting for you there (Ctrl+C to stop)[/]")
    r = client.login(cfg, server, a.kind, show)
    out.print("[green]signed in[/]" + (f" as @{safe(r['handle'])}" if r.get("handle") else "") + ". Nothing has been published or sent")
    if not r.get("approved", True):
        out.print(f"[yellow]One more step.[/] On a computer you already use, run: [bold]pt devices approve {safe(r['code'])}[/]\n"
                  "[dim]Until then this one can't publish or send anything. If you don't have the other one any more, remove it on your account page, then run pt login again here[/]")
        return
    out.print("[dim]publish your profile: pt publish    join your company: pt org join[/]")


def cmd_logout(a, cfg):
    from ..cloud import client
    if cfg.get("account.mode") != "cloud":
        out.print("not signed in")
        return
    client.logout(cfg)
    out.print("signed out. This computer's numbers are off your public profile; your account still exists")


def cmd_devices(a, cfg):
    from ..cloud import client
    rows = client.devices(cfg)
    if a.action == "approve":
        if not a.code:
            fail("give the code the new computer shows: pt devices approve XXXX-XXXX-XXXX-XXXX")
        d = next((d for d in rows if d["code"] == client.clean_code(a.code)), None)
        if not d:
            fail("no computer on your account has that code")
        if d["approved"]:
            out.print("that one is already approved")
        elif sure(f"Let the {d['kind']} with code {d['code']} publish and send as you?", a.yes):
            client.approve(cfg, d["code"])
            out.print("[green]approved[/]")
        return
    tb = table("computer", "code", "", "added")
    for d in rows:
        tb.add_row(safe(d["kind"]), safe(d["code"]), "this one" if d["me"] else "" if d["approved"] else "[yellow]waiting for approval[/]", safe(d["added"]))
    out.print(tb)


def add(command):
    from ..cloud.client import KINDS
    s = command("accounts", cmd_accounts, "the AI accounts you use: name them, leave one out of sharing")
    s.add_argument("which", nargs="?", help="number, name or id from the list")
    s.add_argument("--name", help="what to call it, on this computer only")
    s.add_argument("--share", choices=["yes", "no"], help="count it on leaderboards, cards and posters")
    s.add_argument("--sync", choices=["yes", "no"], help="count it in company sync")
    s.add_argument("--plan", type=float, metavar="USD", help="what its subscription costs a month")
    s.add_argument("--same-as", metavar="N", help="it's the same account as another one in the list")
    s.add_argument("--json", action="store_true")
    s = command("online", cmd_online, "allow the network: price updates, and what you ask for")
    s.add_argument("--yes", "-y", action="store_true")
    command("offline", cmd_offline, "no network at all (how it starts)")
    s = command("login", cmd_login, "sign in through your browser, to publish or join your company")
    s.add_argument("--server", help="address of the Promptempo site")
    s.add_argument("--kind", choices=KINDS, default="laptop", help="what your other computers call this one")
    s.add_argument("--no-open", action="store_true", help="only print the link")
    command("logout", cmd_logout, "disconnect this computer and take its numbers off your profile")
    s = command("devices", cmd_devices, "the computers on your account, and letting a new one in")
    s.add_argument("action", nargs="?", choices=["list", "approve"], default="list")
    s.add_argument("code", nargs="?")
    s.add_argument("--yes", "-y", action="store_true")
