"""The commands for showing off: me, flex, wrapped, poster, card, publish, unpublish, leaderboard, statusline, keys."""
from __future__ import annotations

import datetime as dt
import json
import sys
import webbrowser
from pathlib import Path

from .. import accounts, db
from ..analysis import insights
from ..analysis.periods import FIRST_DAY, midnight, resolve_range
from ..text import compact, money, size
from .output import fail, out, safe, show_json, table, write

NETWORKS = ["x", "bluesky", "threads", "linkedin", "reddit", "whatsapp"]
RANGES = "7d, 30d, 90d, all, YYYY-MM"


# ---- you ---------------------------------------------------------------------------------

def _amount(unit, v):
    return money(v) if unit == "$" else f"{v:g}h" if unit == "h" else compact(v)


def _axis(x):
    at = round(x["lean"] * 24)
    bar = f"[dim]{'─' * at}[/][bold blue]●[/][dim]{'─' * (24 - at)}[/]"
    lo, hi = ("bold", "dim") if x["name"] == x["lo"] else ("dim", "bold")
    if x["known"]:
        why = (f"{x['value']:.0%}" if x["id"] in ("clock", "pace") else f"{x['value']:,.0f}") + " " + x["what"]
    else:
        why = "not recorded"
    return f"[{lo}]{x['lo']:>9}[/]  {bar}  [{hi}]{x['hi']:<9}[/]  [dim]{why}[/]"


def cmd_me(a, cfg):
    start, end, label = resolve_range(a.range)
    r = insights.cached(db.connect(), cfg, start, end)
    if a.json:
        show_json(r)
        return
    p, who, st, lv = r["period"], r["persona"], r["streak"], r["level"]
    if who:
        out.print(f"\n[bold]{who['name']}[/]  [dim]{who['code']}[/]\n{who['line']}\n")
        for x in who["axes"]:
            out.print(_axis(x))
    else:
        out.print(f"\nNo vibe type yet. It takes {insights.MIN_PROMPTS} prompts; this period has {p['prompts']}.")
    late = ", nothing yet today" if st["current"] and not st["active_today"] else ""
    out.print(f"\n[bold]Level {lv['n']} {lv['rank']}[/]  [dim]{money(lv['next_at'] - lv['cost'])} to level {lv['n'] + 1}[/]"
              f"    [bold]{st['current']}-day streak[/]  [dim]best {st['longest']}{late}[/]")
    out.print(f"{label}: [bold]{money(p['cost'])} at API prices[/], {p['prompts']:,} prompts, {p['tool_calls']:,} tool calls, [dim]{compact(p['tokens'])} tokens[/]")
    for x in r["quests"]["list"]:
        out.print("  " + ("[green]done[/]" if x["done"] else "[dim]" + format(x["progress"], ">4.0%") + "[/]") + f"  {x['name']}  [dim]{x['what']}[/]")
    if r["plan"]:
        out.print(f"{money(r['plan']['value_30d'])} of API value in 30 days for {money(r['plan']['usd_month'])} a month: [bold]{r['plan']['leverage']}x[/]")
    for t in r["traits"][:4]:
        out.print(f"  {safe(t['name'])}  [dim]{safe(t['detail'])}[/]")
    tb = table("badge", "tier", ">now", ">next", "", title=f"Badges: {r['badges']} of {r['badges_total']}")
    for x in sorted(r["achievements"], key=lambda x: -x["tier"]):
        tb.add_row(x["name"], x["tier_name"] or "[dim]not yet[/]", _amount(x["unit"], x["value"]), _amount(x["unit"], x["next"]) if x["next"] else "done", f"[dim]{x['what']}[/]")
    out.print(tb)


def cmd_statusline(a, cfg):
    """One short line from what's already collected. Never collects or computes, so it's safe to call often."""
    try:
        con = db.connect(readonly=True)
    except SystemExit:
        print("promptempo: run pt")
        return
    cost = con.execute("SELECT total(cost) FROM usage WHERE ts>=?", (midnight(dt.date.today()),)).fetchone()[0]
    bits = [f"{money(cost)} today"]
    row = con.execute("SELECT v FROM meta WHERE k LIKE ? ORDER BY k DESC LIMIT 1", (f"insights:{FIRST_DAY}:%",)).fetchone()
    if row:
        r = json.loads(row[0])["value"]
        bits += [f"{r['streak']['current']}d streak", f"level {r['level']['n']}"] + ([r["persona"]["name"]] if r["persona"] else [])
    print(" · ".join(bits))


# ---- pictures and cards ------------------------------------------------------------------

def _picture(a, name: str, png: bytes) -> Path:
    return write(a.output or f"promptempo-{name}.png", png)


def _open(file: Path) -> None:
    webbrowser.open(file.resolve().as_uri())


def cmd_flex(a, cfg):
    from ..share import poster, publish
    con = db.connect()
    start, end, label = resolve_range(a.range)
    k = publish.kit(con, cfg, start, end, label)
    file = _picture(a, f"{a.template}-{dt.date.today()}", poster.render(con, cfg, a.template, None, start, end, a.theme, handle=a.handle, label=label))
    out.print(f"wrote [bold]{safe(file)}[/]\n")
    print(k["text"] + "\n")
    if a.to:
        out.print(f"[dim]opening {a.to}; attach the image yourself, links can't carry one[/]")
        webbrowser.open(k["links"][a.to])
    else:
        out.print(f"[dim]post it: pt flex --to NETWORK ({', '.join(NETWORKS)})[/]")


def cmd_wrapped(a, cfg):
    from ..share import wrapped
    cfg.allow("cards")
    today = dt.date.today()
    year = a.year or (today.year if today.month > 1 else today.year - 1)        # in January it's still about last year
    if a.plan is not None:
        cfg.set("insights.plan_usd_month", a.plan or None)
        cfg.save()
    f = wrapped.facts(db.connect(), cfg, year, a.handle)
    kind = "wrappedstory" if a.story else "wrapped"
    file = _picture(a, f"{year}-{kind}", wrapped.render(f, kind, a.theme))
    out.print(f"wrote [bold]{safe(file)}[/]. It was made here and hasn't been sent anywhere\n")
    print(wrapped.text(f))
    if not f["plan"] and f["cost"]:
        out.print("\n[dim]Say what your subscription costs and it becomes the headline: pt wrapped --plan 100\nSeveral accounts: pt accounts 1 --plan 100[/]")
    if a.open:
        _open(file)


def cmd_poster(a, cfg):
    from ..share import poster
    if a.list:
        for t in poster.templates():
            out.print(f"[bold]{t['id']}[/]  {t['width']}×{t['height']}  {t['description']}")
        return
    png = poster.render(db.connect(), cfg, a.template, a.range, a.start, a.end, a.theme, a.tools.split(",") if a.tools else None, a.handle)
    file = _picture(a, f"{a.template}-{dt.date.today()}", png)
    out.print(f"wrote {safe(file)} ({size(len(png))})")
    if a.open:
        _open(file)


def cmd_card(a, cfg):
    from ..share import card
    if a.action == "verify":
        if not a.file:
            fail("give the card: pt card verify card.json")
        try:
            data = json.loads(Path(a.file).read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError) as e:
            fail(f"can't read card: {e}")
        r = card.verify(data)
        out.print(("[green]valid[/]" if r["valid"] else "[red]invalid[/]") + f" · key {safe(r['key'])} · {safe(r['reason'])}")
        sys.exit(0 if r["valid"] else 2)
    made = card.build(db.connect(), cfg, a.range, a.start, a.end, {"daily": a.daily})
    if a.output:
        out.print(f"wrote {safe(write(a.output, json.dumps(made, indent=2)))} · signed by {made['signature']['key']}")
    else:
        show_json(made)


def cmd_keys(a, cfg):
    from ..share import keys
    _, info = keys.load_or_create()
    out.print(f"fingerprint  [bold]{info['fingerprint']}[/]\npublic key   {info['public_key']}\ncreated      {info.get('created')}\n"
              f"[dim]stored in {safe(keys.key_dir())} (private key never leaves this machine)[/]")


# ---- the leaderboard ---------------------------------------------------------------------

def _describe(doc, url, con, cfg):
    from ..share.publish import SHOWN
    w = doc["windows"]["all"]
    crew = f" in crew {doc['crew']}" if doc["crew"] else ""
    cost = f", {money(w['cost'])} at API prices" if "cost" in w else ""
    out.print(f"Publishing [bold]@{doc['handle']}[/]{crew} to [bold]{safe(url)}[/]. Anyone can see:\n"
              f"  vibe type {doc['type'] or '(none yet)'}, level {doc['level']}, streak, badges, records\n"
              f"  {compact(w['tokens'])} tokens, {w['prompts']:,} prompts, {w['calls']:,} tool calls{cost}; the same for 7 and 30 days")
    if also := [n for k, n in SHOWN if k in doc]:
        out.print(f"  {', '.join(also)}")
    if left := [safe(r["label"]) for r in accounts.overview(con, cfg) if not r["share"]]:
        out.print(f"  left out: {', '.join(left)}")
    out.print("[dim]Never sent: your name, email, accounts, computer, prompts, titles, project names, paths. See the exact document with --dry-run.\n"
              f"Publishing means you agree to {safe(url)}/terms. Using the app doesn't.\n"
              "Leave something out: pt config set share.include.cost false (or hours, months, tools, models)[/]")


def cmd_publish(a, cfg):
    from ..share import profile, publish
    con = db.connect()
    doc = profile.body(con, cfg, a.handle, a.crew, a.real_name)
    if a.dry_run:
        show_json(doc)
        return
    _describe(doc, publish.endpoint(cfg), con, cfg)
    if not sys.stdin.isatty():              # on purpose there is no flag to skip this
        fail("publishing has to be confirmed by a person: run this in a terminal")
    if input("This will be public. Type yes to publish it: ").strip().lower() != "yes":
        out.print("nothing sent")
        return
    r = publish.publish(con, cfg, a.handle, a.crew, a.real_name, publish.parts(doc))
    out.print(f"[green]live[/] at [bold]{safe(r['url'])}[/]" + (f"  rank {safe(r['rank'])} of {safe(r['of'])} by API value" if r.get("rank") else ""))
    if not cfg.get("share.auto_publish"):
        out.print("[dim]refresh it daily: pt config set share.auto_publish true (uses the schedule from pt setup --schedule)[/]")


def cmd_unpublish(a, cfg):
    from ..share import publish
    r = publish.unpublish(cfg)
    out.print(f"removed @{safe(r['handle'])}" if r.get("deleted") else f"@{safe(r['handle'])} wasn't published")


def cmd_leaderboard(a, cfg):
    url = (cfg.get("share.published") or {}).get("url") or cfg.get("share.endpoint")
    if not url:
        fail("no leaderboard yet. Sign in first: pt login")
    webbrowser.open(url)


def add(command):
    s = command("me", cmd_me, "your vibe type, level, streak and badges")
    s.add_argument("--range", "-r", default="all", help=f"period for the vibe type: {RANGES}")
    s.add_argument("--json", action="store_true")
    s = command("flex", cmd_flex, "make your card, and the post to go with it")
    s.add_argument("--to", choices=NETWORKS, help="open this network with the text filled in")
    s.add_argument("--template", "-t", choices=["type", "link", "typestory"], default="type")
    s.add_argument("--range", "-r", default="all", help=RANGES)
    s.add_argument("--theme", choices=["dark", "light"], default="dark")
    s.add_argument("--handle")
    s.add_argument("-o", "--output")
    s = command("wrapped", cmd_wrapped, "your year in one picture: what your subscription was worth")
    s.add_argument("--year", type=int)
    s.add_argument("--plan", type=float, metavar="USD", help="what your AI subscription costs a month")
    s.add_argument("--story", action="store_true", help="tall, for stories")
    s.add_argument("--theme", choices=["dark", "light"], default="dark")
    s.add_argument("--handle")
    s.add_argument("--open", action="store_true", help="show it")
    s.add_argument("-o", "--output")
    s = command("poster", cmd_poster, "make a shareable PNG poster")
    s.add_argument("--template", "-t", default="summary")
    s.add_argument("--range", "-r", default="30d", help=RANGES)
    s.add_argument("--from", dest="start")
    s.add_argument("--to", dest="end")
    s.add_argument("--theme", choices=["dark", "light"], default="dark")
    s.add_argument("--tools")
    s.add_argument("--handle")
    s.add_argument("-o", "--output")
    s.add_argument("--open", action="store_true")
    s.add_argument("--list", action="store_true", help="list templates")
    s = command("card", cmd_card, "signed stat card: create or verify")
    s.add_argument("action", choices=["create", "verify"])
    s.add_argument("file", nargs="?", help="verify: card JSON file")
    s.add_argument("--range", "-r", default="30d")
    s.add_argument("--from", dest="start")
    s.add_argument("--to", dest="end")
    s.add_argument("--daily", action="store_true", help="include the per-day series")
    s.add_argument("-o", "--output")
    s = command("publish", cmd_publish, "put your profile on a leaderboard (shows what's sent and asks first)")
    s.add_argument("--handle", help="your public name")
    s.add_argument("--crew", help="also rank with a group: a team, school or friends")
    s.add_argument("--dry-run", action="store_true", help="print exactly what would be sent")
    s.add_argument("--real-name", action="store_true", help="allow a handle or crew that matches your own name")
    command("unpublish", cmd_unpublish, "take your profile off the leaderboard")
    command("leaderboard", cmd_leaderboard, "open the leaderboard in your browser")
    command("statusline", cmd_statusline, "one short line for a status bar or shell prompt")
    command("keys", cmd_keys, "this device's signing key")
