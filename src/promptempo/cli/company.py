"""Company workspaces: org (join, rules, and the tools for admins and execs) and sync."""
from __future__ import annotations

import csv
import getpass
import io
import json
import os
import sys
from pathlib import Path

from ..text import csv_cell, money, plain
from .output import fail, out, safe, show_json, sure, table

FILE_ACTIONS = ("report", "compare")        # work on a file from the site too, without the network


def cmd_org(a, cfg):
    from ..cloud import admin
    if a.action == "join":
        return _join(a, cfg)
    if a.action == "use":
        from ..cloud import client
        org = client.use_org(cfg, a.rest[0] if a.rest else "")
        out.print(f"using {safe(org['name'])}" if org else "no such workspace")
        return
    if a.source and a.action not in FILE_ACTIONS:
        fail("--from works with report and compare")
    if a.source:
        return _trusting(admin, lambda: _look(a, admin.open_file(a.source, a.days)))
    if a.action == "board" and not a.rest and cfg.get("privacy.offline") and cfg.get("account.org"):
        return _colleagues(cfg, cfg.get("account.org"))             # the last list is kept on this computer
    org = _org(cfg)
    if a.action in MINE and not (a.action == "board" and a.rest):
        return MINE[a.action](a, cfg, org)
    _trusting(admin, lambda: ADMIN[a.action](a, cfg, org))


def _trusting(admin, do):
    """Run it; if the company's key isn't one we trust yet, agree on it and run it again."""
    try:
        return do()
    except admin.NotTrusted as e:
        _trust(e)
    return do()


def _trust(e):
    """Agree on the company's key by comparing its code with somebody, not by taking the server's word."""
    from ..cloud import vault
    out.print(("[yellow]The company's encryption key changed.[/] " if e.changed else "") + f"Company code: [bold]{vault.code(e.public)}[/]\n"
              "Ask an admin who already has access to read you theirs (pt org admins), by phone or in person")
    if not sure("Is it the same?"):
        fail("not trusted, so nothing was opened. Somebody may be trying to read along")
    vault.trust(e.company, e.public)


def _org(cfg) -> dict:
    from ..cloud import client
    if cfg.get("account.mode") != "cloud":
        fail("sign in first with `pt login`")
    org = client.refresh_org(cfg)
    if not org:
        found = client.workspaces(cfg)
        fail("you're in several workspaces. Pick one:\n" + "\n".join(f"  pt org use {c['id']}    {c['name']}" for c in found) if found else
             "you aren't in a company workspace. Join with `pt org join`, or create one on the site under Company")
    return org


# ---- for everybody in it ---------------------------------------------------------------------

def _pace(hours) -> str:
    return {0: "only when you run pt sync", 24: "once a day", 12: "twice a day", 1: "every hour"}.get(hours or 0, f"every {hours} hours")


def _rules(org):
    from ..cloud.client import COMPARE, DETAIL, TEAM
    p = org["policy"]
    out.print(f"[bold]{safe(org['name'])}[/]\n  who sees what  {COMPARE[p['compare']]}\n" +
              (f"  colleagues see {TEAM[p.get('team', 'off')]}\n" if p["compare"] == "sealed" else "") +
              f"  sent           {DETAIL[p['detail']]}\n  how often      {_pace(p.get('push_hours'))}\n  kept           {p['keep_days']} days\n"
              "  never sent     prompts, replies, titles, projects, paths, hours of the day, computer names")


def _join(a, cfg):
    from ..cloud import client
    if not a.rest and not sys.stdin.isatty():
        fail("give the invite link or company key")
    ticket = a.rest[0] if a.rest else getpass.getpass("Invite link or company key (hidden): ")
    seen = client.look(cfg, ticket)
    _rules(seen)
    if not sure("Join under these rules?", a.yes):
        return
    name = a.name or (input("Your name, as its admins will see it: ") if sys.stdin.isatty() else "")
    org = client.join_org(cfg, ticket, name, seen)
    out.print("[green]joined[/]" if org["status"] == "active" else "asked to join. An admin has to let you in")
    _automatic(cfg, org, a)
    out.print("[dim]Mark which accounts are for work: pt accounts 1 --sync yes\nThen see what would be sent: pt sync --dry-run[/]")


def _automatic(cfg, org, a):
    """Offer the schedule the company asks for. It only starts with a yes on this computer."""
    hours = org["policy"].get("push_hours")
    if not hours or cfg.get("sync.enabled"):
        return
    if a.auto or (not a.yes and sys.stdin.isatty() and sure(f"{plain(org['name'])} asks for automatic sending, {_pace(hours)}. Turn it on?")):
        _schedule(cfg, True)


def _schedule(cfg, on: bool):
    from ..setup import schedule
    cfg.set("sync.enabled", on)
    cfg.save()
    if on and schedule.status() != "installed":
        for line in schedule.schedule(30):
            out.print(f"[dim]{safe(line)}[/]")
    out.print("automatic sending is on. See what went out with `pt privacy log`, stop with `pt sync --auto off`" if on else "automatic sending is off")


def _status(a, cfg, org):
    from ..cloud import client, vault
    _rules(org)
    out.print(f"  you            {org['role']}" + (", waiting for an admin" if org["status"] != "active" else "") +
              (", [yellow]rules not accepted here: pt org accept[/]" if client.needs_reading(org) else "") +
              (", company key installed" if vault.employee_key(org["id"]) else "") + (", sending automatically" if cfg.get("sync.enabled") else ""))
    if key := vault.trusted(org["id"]):
        out.print(f"  company code   {vault.code(key)}, the key your numbers are locked to. Your admin sees the same one in pt org admins")


def _accept(a, cfg, org):
    from ..cloud import client
    _rules(org)
    if sure("Accept these rules?", a.yes):
        _automatic(cfg, client.accept_org(cfg, org), a)
        out.print("accepted")


def _leave(a, cfg, org):
    from ..cloud import client
    if sure(f"Leave {plain(org['name'])} and delete your numbers there?", a.yes):
        client.leave_org(cfg)
        out.print("left, and your numbers were deleted")


def _forget_key(a, cfg, org):
    from ..cloud import vault
    vault.forget_employee_key(org["id"])
    out.print(f"removed your key for {safe(org['name'])} from this computer")


def _colleagues(cfg, org):
    """What colleagues see of each other: the newest list, or the last one kept here when that can't be had."""
    from ..cloud import client, vault
    got = vault.last_board(org["id"]) if cfg.get("privacy.offline") else client.colleagues(cfg, org)
    if not got:
        fail("no list on this computer yet, and Promptempo is offline")
    _show_board(got["board"])
    out.print(f"[dim]Made {safe(got['made'][:10])} by an admin, opened on this computer. It counts activity, not whether the work was good[/]")


def _show_board(b):
    tools = b["level"] == "tools"
    tb = table("", "person", ">API value", ">prompts", *(["main tool", "main model"] if tools else []))
    for i, p in enumerate(b["people"], 1):
        tb.add_row(str(i), safe(p["name"]), money(p["cost"]), f"{p['prompts']:,}", *([safe(p["tool"]), safe(p["model"])] if tools else []))
    out.print(f"[bold]{safe(b['company'])}[/]  {safe(b['since'])} to {safe(b['to'])}")
    out.print(tb)


MINE = {"status": _status, "accept": _accept, "leave": _leave, "forget-key": _forget_key, "board": lambda a, cfg, org: _colleagues(cfg, org)}


# ---- for its admins ----------------------------------------------------------------------------

def _lock(a, cfg, org):
    from ..cloud import admin
    again = org["policy"]["compare"] == "sealed"
    out.print(("This makes a new key. [bold]All employee keys stop working and the locked numbers are deleted[/], and you hand out new keys." if again else
               "From now on numbers are locked on each person's computer, and only people you let in can open them.\n"
               "[bold]Numbers already sent are deleted[/], everyone needs a key from you, and admins and execs will see people by name.") +
              "\nIf every computer that can open them is lost, the numbers are too. Employees can send them again after a new start.")
    if sure("Go on?", a.yes):
        out.print(f"[green]encrypted[/]. Company code: [bold]{admin.lock(cfg, org, again)}[/]\n"
                  "[dim]next: pt org issue \"Sam Rivera\" --team Product    and let a second person in: pt org admins[/]")


def _people(a) -> list[tuple[str, str]]:
    """(name, team) from the command line and from a CSV with name and team."""
    people = [(n, a.team or "") for n in a.rest]
    if a.file:
        with open(Path(a.file).expanduser(), newline="", encoding="utf-8-sig") as f:
            people += [(r[0], r[1] if len(r) > 1 else "") for r in csv.reader(f) if r and r[0].strip() and r[0].strip().lower() != "name"]
    return people


def _issue(a, cfg, org):
    from ..cloud import admin
    people = _people(a)
    if not people:
        fail('name the people: pt org issue "Sam Rivera" --team Product, or --file people.csv with name and team')
    target = Path(a.output).expanduser() if a.output else None
    if target and target.exists():
        fail(f"{target} already exists")
    made = admin.issue(cfg, org, people)
    if target:
        with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows([("name", "team", "company_key"), *([csv_cell(v) for v in row] for row in made)])
        out.print(f"wrote {len(made)} keys to {safe(target)}. Delete it once they're handed out")
    else:
        for name, team, key in made:
            out.print(f"[bold]{safe(name)}[/]" + (f"  [dim]{safe(team)}[/]" if team else ""))
            print(key)
    out.print("[dim]Give each person theirs over something private, like your password manager. They run `pt org join` and paste it.\n"
              "A key isn't shown again and works for one person only[/]")


def _revoke(a, cfg, org):
    from ..cloud import admin
    if not a.rest:
        fail('name the person: pt org revoke "Sam Rivera"')
    out.print(f"{safe(admin.revoke(cfg, org, ' '.join(a.rest)))}'s key is off. What they sent stays until you remove them on the site")


def _team(a, cfg, org):
    from ..cloud import admin
    if len(a.rest) != 2:
        fail('pt org team "Sam Rivera" Product')
    admin.set_team(cfg, org, *a.rest)
    out.print(f"{safe(a.rest[0])} is in {safe(a.rest[1])}")


def _keys(a, cfg, org):
    from ..cloud import admin, vault
    st = admin.status(cfg, org)
    tb = table("name", "team", "used by", "key", "state")
    for k in admin.labels(org, st, admin.open_key(org, st)):
        tb.add_row(safe(k["name"]) if k["name"] else "[red]not made by an admin[/]", safe(k["team"]), safe(k["used_by"]) if k["used_by"] else "[dim]nobody yet[/]",
                   vault.code(k["public"]), "off" if k["revoked"] else "works")
    out.print(tb)


def _admins(a, cfg, org):
    """List who can open the numbers; ask for access from a new computer; let a waiting one in."""
    from ..cloud import admin, vault
    st = admin.status(cfg, org)
    if not st["me"]:
        st = admin.ask(cfg, org)
        out.print("asked for access from this computer")
    mine, can = st["me"]["public"], bool(st["me"]["wrapped"])
    state = lambda opens, otherwise: "can open the numbers" if opens else f"[yellow]{otherwise}[/]"
    out.print(f"company code   [bold]{vault.code(st['public'])}[/]\nthis computer  [bold]{vault.code(mine)}[/]  " + state(can, "waiting: somebody who can open them runs pt org admins"))
    if can and vault.trusted(org["id"]) != st["public"]:
        _trust(admin.NotTrusted(org["id"], st["public"], vault.trusted(org["id"]) is not None))
    for x in (x for x in st["admins"] if x["public"] != mine):
        out.print(f"  {safe(x['name'])}, {safe(x['role'])}  {vault.code(x['public'])}  " + state(x["open"], "waiting"))
        if not x["open"] and can and org["role"] != "exec" and sys.stdin.isatty():
            out.print("  Ask them to read the code from their own screen")
            if sure(f"  Is it the same, and may {plain(x['name'])} see everyone's numbers?"):
                admin.grant(cfg, org, st, x["public"])
                out.print("  let in")


def _share(a, cfg, org):
    from ..cloud import admin
    board = admin.status(cfg, org)["board"]
    if not board:
        fail("the company isn't on the company leaderboard. The owner can turn that on at the site, under People and rules")
    n = admin.board_numbers(admin.open_rows(cfg, org, 30), board)
    out.print(f"[bold]This becomes public[/] on the company leaderboard, for the last 30 days:\n  name           {safe(n['name'])}\n"
              f"  per person     {money(n['each'])}, {n['prompts']:,.0f} prompts" +
              (f"\n  whole company  {money(n['total'])} from {n['people']} people" if "total" in n else "") + "\n[dim]Nothing else is sent. Everything stored stays locked[/]")
    if sure("Send it?", a.yes):
        admin.share(cfg, org, n)
        out.print("on the board. It comes off after 35 days unless you send new numbers")


def _send_board(a, cfg, org):
    from ..cloud import admin
    level = org["policy"].get("team", "off")
    if a.rest != ["send"]:
        fail("pt org board, or pt org board send")
    if level == "off":
        fail("the rules say colleagues see nothing about each other. Change that on the site, under People and rules")
    data = admin.open_rows(cfg, org, a.days)
    board = admin.team_list(data, level)
    _show_board(board)
    quiet = sum(1 for p in admin.report(data)["people"] if p["seen"]) - len(board["people"])
    if quiet:
        out.print(f"[dim]{quiet} more sent numbers but haven't agreed to show them to colleagues, so they aren't on it[/]")
    if sure("Send this to everybody who sends numbers, encrypted?", a.yes):
        n = admin.send_team(cfg, org, data, board)
        out.print(f"sent, for {n} {'computer' if n == 1 else 'computers'}. People see it with pt org board")


def _look_online(a, cfg, org):
    from ..cloud import admin
    _look(a, admin.open_rows(cfg, org, a.days))


ADMIN = {"lock": _lock, "issue": _issue, "revoke": _revoke, "team": _team, "keys": _keys, "admins": _admins, "share": _share, "board": _send_board,
         "report": _look_online, "compare": _look_online}


# ---- reports -------------------------------------------------------------------------------------

COLS = [("cost", "API value"), ("prior", "before"), ("prompts", "prompts"), ("days", "days"), ("per_prompt", "per prompt"), ("cache", "cache hits")]
WORK = [("edits", "edits"), ("hours", "agent hours"), ("per_edit", "per edit")]


def _cell(k, v):
    if v is None:
        return "–"
    return money(v) if k in ("cost", "prior", "per_prompt", "per_edit") else f"{v:.0%}" if k == "cache" else f"{v:,.1f}" if k == "hours" else f"{v:,.0f}"


def _caveat(work):
    out.print("[dim]Opened on this computer. This counts activity, not whether the work was good" + (". Edits made through shell commands aren't counted" if work else "") + "[/]")


def _look(a, data):
    from ..cloud import admin
    if a.action == "report":
        return _report(a, admin.report(data))
    if not a.rest or len(a.rest) > 2:
        fail('pt org compare "Sam Rivera" "Hana Sato", or a team name. One name compares with everyone')
    _compare(a, admin.side(data, a.rest[0]), admin.side(data, a.rest[1] if len(a.rest) == 2 else "everyone"), data["work"])


def _report(a, r):
    cols = COLS + (WORK if r["work"] else [])
    if a.json:
        show_json(r)
        return
    if a.csv:
        buf = io.StringIO()
        csv.writer(buf).writerows([["name", "team", *[k for k, _ in cols]], *[[csv_cell(p["name"]), csv_cell(p["team"]), *[p[k] for k, _ in cols]] for p in r["people"]]])
        print(buf.getvalue(), end="")
        return
    t = r["total"]
    trend = f", {(t['cost'] - t['prior']) / t['prior']:+.0%} on the {r['days']} days before" if t["prior"] else ""
    out.print(f"[bold]{safe(r['company'])}[/]  {r['since']} to {r['to']}\n{money(t['cost'])} at API prices{trend}. {t['people']} of {len(r['people'])} people with a key sent something" +
              (f"\n{t['edits']:,} edits by agents, {t['hours']:,.0f} agent hours" if r["work"] else ""))
    person = lambda x: safe(x["name"]) + (f"  [dim]{safe(x['team'])}[/]" if x["team"] else "")
    for title, rows, who in (("team", r["teams"], lambda x: f"{safe(x['team'])} ({x['size']})"), ("person", [p for p in r["people"] if p["seen"]], person)):
        if rows:
            tb = table(title, *(">" + h for _, h in cols))
            for x in rows:
                tb.add_row(who(x), *[_cell(k, x[k]) for k, _ in cols])
            out.print(tb)
    for s in r["signals"]:
        out.print(f"  [bold]{safe(s['who'])}[/]: {s['title']}. [dim]{safe(s['why'])}[/]")
    if r["refused"]:
        out.print(f"[yellow]{r['refused']} days were left out: they weren't signed with a key an admin made[/]")
    _caveat(r["work"])


def _compare(a, x, y, work):
    if a.json:
        show_json([x, y])
        return
    tb = table("", ">" + safe(x["name"]), ">" + safe(y["name"]))
    for k, h in COLS + (WORK if work else []):
        tb.add_row(h, _cell(k, x[k]), _cell(k, y[k]))
    tb.add_row("main tool", *(safe(s["tools"][0][0]) if s["tools"] else "–" for s in (x, y)))
    out.print(tb)
    if x["group"] or y["group"]:
        out.print("[dim]Groups are averages per person who sent something[/]")
    _caveat(work)


# ---- sending ---------------------------------------------------------------------------------------

def cmd_sync(a, cfg):
    from ..cloud import client
    if a.auto:
        if a.auto == "on" and not cfg.get("account.org"):
            fail("join a company workspace first: pt org join")
        _schedule(cfg, a.auto == "on")
        return
    r = client.sync(cfg, a.dry_run)
    d = r["detail"]
    what = f"{d['days']} {'day' if d['days'] == 1 else 'days'} ({d['from']} to {d['to']})" if d["days"] else "nothing new"
    out.print(("would send " if a.dry_run else "sent ") + f"{what} to {safe(d['company'])}" + (", encrypted" if d["encrypted"] else ""))
    if a.dry_run and r["rows"]:
        print(json.dumps(r["rows"] if a.verbose else r["rows"][:3], indent=2))
        if not a.verbose and len(r["rows"]) > 3:
            out.print(f"[dim]3 of {len(r['rows'])} rows. All of them: pt sync --dry-run -v[/]")


def add(command):
    s = command("org", cmd_org, "your company workspace: join, rules, and the tools for admins and execs")
    s.add_argument("action", nargs="?", default="status", choices=["status", "join", "use", "accept", "leave", "forget-key", "report", "compare", "admins", "keys", "issue", "revoke", "team", "lock", "share", "board"])
    s.add_argument("rest", nargs="*", metavar="LINK, KEY OR NAME")
    s.add_argument("--name", help="join: your name, as admins will see it")
    s.add_argument("--yes", "-y", action="store_true", help="don't ask")
    s.add_argument("--auto", action="store_true", help="join, accept: turn on automatic sending if the company asks for it")
    s.add_argument("--days", type=int, default=30, choices=range(1, 366), metavar="DAYS", help="report, compare: how far back, always next to the same time before it")
    s.add_argument("--from", dest="source", metavar="FILE", help="report, compare: open a file downloaded on the site instead of going online")
    s.add_argument("--csv", action="store_true", help="report: as CSV")
    s.add_argument("--json", action="store_true", help="report, compare: as JSON")
    s.add_argument("--team", help="issue: their team")
    s.add_argument("--file", help="issue: a CSV with name and team")
    s.add_argument("-o", "--output", help="issue: write the keys to this file")
    s = command("sync", cmd_sync, "send usage to your company workspace")
    s.add_argument("--dry-run", action="store_true", help="show it and send nothing")
    s.add_argument("--verbose", "-v", action="store_true", help="with --dry-run, every row")
    s.add_argument("--auto", choices=["on", "off"], help="send on a schedule, at the pace your company asks for")
