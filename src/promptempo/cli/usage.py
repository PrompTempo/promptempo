"""Collecting, and looking at what was collected: collect, stats, sessions, session, models, runs, sql."""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time

from rich import box
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .. import core, db, privacy
from ..analysis import pricing, summary
from ..analysis.periods import period, resolve_range
from ..collect import tool_names
from ..text import cents, plain, size, span
from .output import err, fail, out, safe, table

WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]


def tool_name(tool: str) -> str:
    return tool_names().get(tool, safe(tool))


# ---- collecting --------------------------------------------------------------------------

def _show_run(s: dict) -> None:
    prev = s["previous_run"]
    since = f"run #{prev['id']}, {span(time.time() - prev['started'])} ago" if prev else "first run: everything is new"
    gone = f" · {s['files_missing']} newly gone from disk (kept)" if s["files_missing"] else ""
    out.print(Panel(Text.assemble(
        ("+" + cents(s["new_cost"]), "bold"),
        f"  +{s['new_usage']:,} responses · +{s['new_msgs']:,} messages · +{s['new_calls']:,} tool calls · +{s['new_sessions']:,} sessions\n",
        (f"run #{s['run']} · {s['files_read']:,} of {s['files_seen']:,} files read ({size(s['bytes_read'])}), {s['files_skipped']:,} unchanged{gone}", "dim")),
        title=f"since {since}", title_align="left", border_style="blue", box=box.ROUNDED))
    rows = [(t, v) for t, v in s["by_tool"].items() if v.get("new_n") or v.get("new_msgs")]
    if rows:
        tb = table("tool", ">+cost", ">+responses", ">+messages")
        for t, v in rows:
            tb.add_row(tool_name(t), cents(v["new_cost"]), f"{v.get('new_n', 0):,}", f"{v.get('new_msgs', 0):,}")
        out.print(tb)
    if s.get("unpriced"):
        err.print("[yellow]not priced:[/] " + ", ".join(f"{safe(m)} ×{n}" for m, n in s["unpriced"].items()) + "  (pt prices set MODEL ...)")
    if s.get("error"):
        err.print("[yellow]warnings:[/]\n" + "\n".join(safe(line) for line in s["error"].splitlines()))


def _show_totals() -> None:
    con = db.connect()
    try:
        tb = table("", ">cost", ">prompts", ">responses", ">tool calls", ">active days", box=box.SIMPLE_HEAVY, title="Totals (API-equivalent)")
        periods = {r: (label, period(con, start, end)) for r in ("1d", "7d", "30d", "all") for start, end, label in [resolve_range(r)]}
        for r, (label, p) in periods.items():
            tb.add_row("Today" if r == "1d" else label, cents(p["cost"]), f"{p['prompts']:,}", f"{p['responses']:,}", f"{p['tool_calls']:,}", f"{p['active_days']}")
        out.print(tb)
    finally:
        con.close()
    if tools := periods["30d"][1]["tools"]:
        tb = table("tool", ">cost", ">responses", ">prompts", title="Last 30 days by tool")
        for t in tools:
            tb.add_row(safe(t["name"]), cents(t["cost"]), f"{t['responses']:,}", f"{t.get('prompts', 0):,}")
        out.print(tb)
    out.print("[dim]your vibe type: [bold]pt me[/]   share it: [bold]pt flex[/]   dashboard: [bold]pt ui[/]   month by month: [bold]pt stats[/][/]")


def _quietly(cfg, only, prices: bool) -> None:
    """The scheduled run: collect, then send or publish if this person turned that on."""
    s = core.collect(cfg, only=only, refresh_prices=None if prices else False)
    if s.get("error"):
        err.print(safe(s["error"]))
    if cfg.get("sync.enabled"):
        from ..cloud import client
        try:
            client.auto(cfg)
        except ValueError as e:
            err.print(f"sync: {safe(e)}")
    if cfg.get("share.auto_publish"):
        from ..share import publish
        con = db.connect()
        try:
            publish.auto(con, cfg)
        except ValueError as e:
            err.print(f"publish: {safe(e)}")
        finally:
            con.close()


def _collect(cfg, only=None, prices: bool = True) -> None:
    with out.status("collecting…") as st:
        s = core.collect(cfg, only=only, refresh_prices=None if prices else False, progress=lambda a: st.update(f"reading {a.name}…"))
    _show_run(s)


def cmd_collect(a, cfg):
    if a.rescan:
        con = db.connect()
        n = privacy.mark_rescan(con)
        con.close()
        if not a.quiet:
            out.print(f"[dim]re-reading {n} source files from the start[/]")
    only = set(a.only.split(",")) if a.only else None
    (_quietly if a.quiet else _collect)(cfg, only, a.prices)


def cmd_default(a, cfg):
    _collect(cfg)
    _show_totals()


# ---- tables --------------------------------------------------------------------------------

def cmd_stats(a, cfg):
    by = a.by or ("day" if a.month or a.days else "month")
    rows = summary.by_period(db.connect(), by, summary.tools_like(a.tool) if a.tool else None, a.month, a.days)
    if a.json:
        print(json.dumps([{"period": k, **v} for k, v in rows.items()]))
        return
    if not rows:
        out.print("no usage matches")
        return
    total = lambda k: sum(v[k] for v in rows.values())
    tb = Table(box=box.SIMPLE_HEAVY, header_style="dim", show_footer=True)
    for name, foot, justify in (
            (by.title(), "Total", "left"), ("Cost", cents(total("cost")), "right"), ("Prompts", f"{total('prompts'):,}", "right"),
            ("Responses", f"{total('n'):,}", "right"), ("Tool calls", f"{total('calls'):,}", "right"), ("Sessions", "", "right"),
            ("Output tok", f"{total('out'):,}", "right"), ("$/prompt", "", "right"), ("Top model", "", "left")):
        tb.add_column(name, footer=foot, justify=justify)
    for k, v in rows.items():
        tb.add_row(f"{k} {WEEKDAYS[int(k)]}" if by == "weekday" else k, cents(v["cost"]), f"{v['prompts']:,}", f"{v['n']:,}", f"{v['calls']:,}", f"{v['sess']:,}",
                   f"{v['out']:,}", cents(v["cost"] / v["prompts"]) if v["prompts"] else "–", safe(v["top_model"]))
    out.print(tb)


def cmd_sessions(a, cfg):
    rows = summary.sessions(db.connect(), a.search or "", summary.tools_like(a.tool) if a.tool else None, a.sort, a.top)
    if a.json:
        print(json.dumps(rows))
        return
    tb = table("session", "tool", "last active", ">hours", ">prompts", ">responses", ">tool calls", ">cost")
    tb.columns[0].overflow, tb.columns[0].max_width = "fold", 56
    for r in rows:
        tb.add_row(Text.assemble(r["title"] or "untitled", "\n", (f"{r['project'] or '—'} · {r['sid'][:8]}", "dim")), tool_name(r["tool"]), r["last_active"] or "",
                   f"{r['hours'] or 0:.1f}", f"{r['prompts']:,}", f"{r['responses']:,}", f"{r['tool_calls']:,}", cents(r["cost"]))
    out.print(tb)


def cmd_session(a, cfg):
    con = db.connect()
    found = summary.find_session(con, a.id)
    if not found:
        fail(f"no session matches {a.id!r}")
    if len(found) > 1:
        err.print("[yellow]more than one session matches; showing the most expensive[/]")
    s = summary.session(con, *found[0])
    info = Table.grid(padding=(0, 2))
    for k, v in (("tool", tool_name(s["tool"])), ("session", s["sid"]), ("project", s["project"] + (f"  ({s['path']})" if s["path"] else "")),
                 ("active", f"{s['started']} → {s['last']} ({s['hours']:.1f} h)"), ("prompts / replies", f"{s['prompts']:,} / {s['replies']:,}"),
                 ("responses", f"{s['responses']:,}"), ("tool calls", f"{s['tool_calls']:,}"), ("cost", cents(s["cost"]))):
        info.add_row(Text(k, "dim"), Text(v))
    out.print(Panel(info, title=Text(s["title"]), title_align="left", border_style="blue"))
    tb = table("model", ">responses", ">input", ">output", ">cache read", ">cache write", ">cost", title="models")
    for model, *counts, cost in s["models"]:
        tb.add_row(safe(model), *(f"{n:,}" for n in counts), cents(cost))
    out.print(tb)
    if s["calls"]:
        out.print("[dim]top tool calls:[/] " + ", ".join(f"{safe(name)} ×{n}" for name, n in s["calls"][:10]))


def cmd_runs(a, cfg):
    tb = table(">run", "when", ">took", ">files read", ">data", ">+responses", ">+messages", ">+sessions", ">+cost", ">total")
    for r in summary.runs(db.connect(), a.n):
        tb.add_row(f"#{r['id']}" + (" ⚠" if r["error"] else ""), f"{dt.datetime.fromtimestamp(r['started']):%Y-%m-%d %H:%M}", f"{r['finished'] - r['started']:.1f}s",
                   f"{r['files_read']:,}/{r['files_seen']:,}", size(r["bytes_read"]), f"{r['new_usage']:,}", f"{r['new_msgs']:,}", f"{r['new_sessions']:,}",
                   cents(r["new_cost"]), cents(r["total_cost"]))
    out.print(tb)


def cmd_models(a, cfg):
    prices = pricing.Pricer(cfg, refresh=False)
    tb = table("model", "tool", ">responses", ">cost", "priced as", ">$/M in", ">$/M out", ">$/M cache read")
    for model, tool, n, cost in db.connect().execute("SELECT model, tool, count(*), sum(cost) FROM usage GROUP BY 1, 2 ORDER BY 4 DESC"):
        key, how = prices.resolve(model)
        p = prices.models.get(key, {}) if key else {}
        tb.add_row(safe(model), tool_name(tool), f"{n:,}", cents(cost), f"{safe(key)} ({how}, {safe(prices.source.get(key))})" if key else "[yellow]not priced[/]",
                   *(f"{p[k]:g}" if p.get(k) is not None else "" for k in ("input", "output", "cache_read")))
    out.print(tb)


# ---- sql -------------------------------------------------------------------------------------

LOOKING = {"table_info", "table_xinfo", "table_list", "index_list", "index_info"}


def _only_looks(action, name, *_) -> int:
    """SQLite asks this about each step of a statement. A connection that can't change its own database could still
    attach another file or write a copy."""
    looks = action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE)
    return sqlite3.SQLITE_OK if looks or (action == sqlite3.SQLITE_PRAGMA and name in LOOKING) else sqlite3.SQLITE_DENY


def cmd_sql(a, cfg):
    con = db.connect(readonly=True)
    con.set_authorizer(_only_looks)
    try:
        cur = con.execute(a.query)
        rows = cur.fetchmany(a.limit)
        more = cur.fetchone()
    except sqlite3.Error as e:
        fail(f"sql: {e}" + (". This only reads" if "authorized" in str(e) else ""))
    cols = [d[0] for d in cur.description or []]
    if a.json:
        print(json.dumps([dict(zip(cols, r)) for r in rows], default=lambda b: b.hex()))
        return
    number = lambda v: isinstance(v, (int, float)) or v is None
    show = lambda v: "" if v is None else f"{v:,.2f}" if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else plain(v)
    tb = table(*((">" if rows and all(number(r[i]) for r in rows) else "") + safe(c) for i, c in enumerate(cols)))
    for r in rows:
        tb.add_row(*(Text(show(v)) for v in r))
    out.print(tb)
    out.print(f"[dim]{len(rows)} rows" + (" (more not shown; use --limit)" if more else "") + f" · views: {', '.join(sorted(db.VIEWS))}[/]")


def add(command):
    s = command("collect", cmd_collect, "read new usage from every tool")
    s.add_argument("--quiet", "-q", action="store_true", help="no output unless something is wrong (for schedulers)")
    s.add_argument("--rescan", action="store_true", help="re-read every source from the start (fills in data after privacy changes)")
    s.add_argument("--only", help="comma-separated tool ids")
    s.add_argument("--no-prices", dest="prices", action="store_false", help="don't refresh price lists")
    s = command("stats", cmd_stats, "usage table: month by month, or day by day with --month/--days")
    s.add_argument("--by", choices=list(summary.PERIODS))
    s.add_argument("--month", help="YYYY-MM")
    s.add_argument("--days", type=int)
    s.add_argument("--tool")
    s.add_argument("--json", action="store_true")
    s = command("sessions", cmd_sessions, "list sessions")
    s.add_argument("--top", type=int, default=20)
    s.add_argument("--search", "-s")
    s.add_argument("--tool")
    s.add_argument("--sort", choices=list(summary.ORDERS), default="cost")
    s.add_argument("--json", action="store_true")
    s = command("session", cmd_session, "details of one session (id prefix)")
    s.add_argument("id")
    command("models", cmd_models, "models used and how each is priced")
    s = command("runs", cmd_runs, "collector run log with what each run added")
    s.add_argument("-n", type=int, default=20)
    s = command("sql", cmd_sql, "read-only SQL against the database")
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=200)
    s.add_argument("--json", action="store_true")
