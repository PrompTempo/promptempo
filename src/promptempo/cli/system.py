"""Looking after the install: sources, doctor, setup, update, config, prices."""
from __future__ import annotations

import json
import sys
import time

from .. import __version__, core, db, paths, privacy
from ..analysis import pricing, summary
from ..config import parse_value
from ..text import size, span
from ..ui.export import web_built
from .output import fail, out, safe, sure, table
from .usage import cmd_models


def cmd_sources(a, cfg):
    found = core.detect(cfg)
    if a.json:
        print(json.dumps([vars(d) for d in found]))
        return
    tb = table("tool", "status", "where", ">files", "notes")
    for c in tb.columns:
        c.overflow = "fold"
    for name, status, r, notes in summary.source_rows(found):
        tb.add_row(safe(name), f"[{'green' if status == 'found' else 'dim'}]{status}[/]" if status else "",
                   safe(r["path"].replace(str(paths.HOME), "~")) + (f"  [dim](device {safe(r['device'])})[/]" if r.get("device") else ""),
                   f"{r['files']:,}" if r["exists"] else "–", safe(notes))
    out.print(tb)
    out.print("[dim]add another location (e.g. a copy synced from a server): "
              "pt config set sources.extra_roots.<tool> '\\[{\"path\": \"~/copy\", \"device\": \"server\"}]'[/]")


def cmd_doctor(a, cfg):
    from ..setup import hook, schedule
    con = db.connect()
    last = con.execute("SELECT started, error FROM runs WHERE finished IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    has_hook, timer, server = hook.installed(), schedule.status(), cfg.get("account.server")
    rows = [
        ("version", __version__, True),
        ("data folder", paths.data_dir(), True),
        ("config", f"{cfg.path}{'' if cfg.path.exists() else ' (defaults)'}", True),
        ("database", f"{paths.db_path()} ({size(paths.db_path().stat().st_size)})", True),
        ("last collection", f"{span(time.time() - last[0])} ago{' with warnings' if last[1] else ''}" if last else "never", bool(last)),
        ("web app", "built" if web_built() else "not built (pt ui shows a placeholder)", web_built()),
        ("Claude Code hook", "installed" if has_hook else "not installed (pt setup)", has_hook),
        ("scheduled collection", timer, timer == "installed"),
        ("network", "offline: nothing goes in or out (pt online)" if cfg.get("privacy.offline") else "online: prices once a day, the rest when you ask (pt offline)", True),
        ("account", f"{cfg.get('account.mode')}{f' · {server}' if server else ''}", True),
        *((f"source: {d.name}", "found" + (" (experimental parser)" if d.experimental else ""), True) for d in core.detect(cfg) if d.found),
    ]
    tb = table("", "", "", show_header=False)
    for what, value, good in rows:
        tb.add_row("[green]ok[/]" if good else "[yellow]–[/]", what, safe(value))
    out.print(tb)


def _wants_hook(yes: bool) -> bool:
    from ..setup import hook
    out.print("[bold]The Claude Code hook[/] is optional. It notes which account or API key each session runs on, so usage can be shown per account. "
              "A key is only kept as a short one-way hash, and it stays on this computer.\n  " + safe("\n  ".join(hook.install(dry_run=True))) +
              "\n[dim]The file is copied first. To take it out: pt setup --uninstall[/]")
    if not yes and not sys.stdin.isatty():
        fail("the hook needs your OK: run this in a terminal, or add --yes, or leave it out with --no-hook")
    return sure("Add it?", yes)


def cmd_setup(a, cfg):
    """Nothing is added to Claude Code's settings before the person has seen what and said yes."""
    from ..setup import hook, schedule
    actions = []
    if a.uninstall:
        actions += hook.install(a.dry_run, uninstall=True)
        actions += schedule.schedule(dry_run=a.dry_run, uninstall=True)
    else:
        timer = a.schedule is not None and not a.no_schedule
        if timer:
            schedule.schedule(a.schedule or 30, dry_run=True)           # says no to an odd number before anything is changed
        if not a.no_hook and paths.claude_dir().exists():
            actions += ["the Claude Code hook is there already"] if hook.up_to_date() else hook.install(a.dry_run) if a.dry_run or _wants_hook(a.yes) else []
        if timer:
            actions += schedule.schedule(a.schedule or 30, a.dry_run)
        if a.handle:
            cfg.set("share.handle", a.handle)
            if not a.dry_run:
                cfg.save()
            actions.append(f"set share.handle = {a.handle}")
    out.print(("[bold]Would do:[/]" if a.dry_run else "[bold]Done:[/]") + "\n  " + "\n  ".join(map(safe, actions or ["nothing to do"])))
    if not a.uninstall and not a.dry_run:
        out.print("[dim]next: run `pt` to collect, `pt ui` for the dashboard. Schedule with `pt setup --schedule 30`.[/]")


def cmd_update(a, cfg):
    from ..setup import updates
    r = updates.check(cfg)
    out.print(r["text"])
    if r["state"] == "offline":
        out.print(f"update it yourself:\n  [bold]{safe(r['command'])}[/]\n[dim]or let it look: pt online, then pt update[/]", soft_wrap=True)
    elif r["state"] == "newer" and (a.check or not r["can_install"] or not sys.stdin.isatty()):
        out.print(f"update with:\n  [bold]{safe(r['command'])}[/]", soft_wrap=True)          # in one line, or it can't be copied
    elif r["state"] == "newer" and sure("Install it now?"):
        updates.install(r["newest"])
        out.print(f"[green]{r['newest']} is installed[/]. If pt ui is running, stop it and start it again")


# ---- settings and prices -------------------------------------------------------------------

def cmd_config(a, cfg):
    if a.action in ("get", "set") and not a.key:
        fail(f"name a setting: pt config {a.action} privacy.offline")
    if a.action == "path":
        print(cfg.path)
    elif a.action == "get":
        print(json.dumps(cfg.get(a.key), indent=2))
    elif a.action == "set":
        if a.value is None:
            fail(f"give a value: pt config set {a.key} VALUE")
        was = cfg.device
        cfg.set(a.key, parse_value(a.value))
        cfg.save()
        if cfg.device != was:
            con = db.connect()
            privacy.rename_computer(con, was, cfg.device)
            con.close()
        if a.key.split(".")[0] == "privacy":
            con = db.connect()
            privacy.scrub(con, cfg)             # the same as `pt privacy set`: what's no longer allowed goes
            con.close()
        out.print(f"{safe(a.key)} = {safe(json.dumps(cfg.get(a.key)))}")
    else:
        print(json.dumps(cfg.data, indent=2))


def _reprice(cfg, said: str, prices=None) -> None:
    unpriced = pricing.recompute(db.connect(), prices or pricing.Pricer(cfg, refresh=False))
    out.print(safe(f"{said}; repriced all stored responses" + (f"; not priced: {dict(unpriced)}" if unpriced else "")))


def _keep(cfg, what: str, model: str, value) -> None:
    """Change one entry of pricing.overrides or pricing.aliases. None takes it out."""
    now = {k: v for k, v in (cfg.get(f"pricing.{what}") or {}).items() if k != model}
    cfg.set(f"pricing.{what}", now if value is None else {**now, model: value})
    cfg.save()


def _update_prices(a, cfg):
    with out.status("fetching price lists…"):
        prices = pricing.Pricer(cfg, refresh=True, force=True)
    for name, status in prices.status.items():
        out.print(f"{safe(name)}: {safe(status)}")
    _reprice(cfg, "done", prices)


def _import_prices(a, cfg):
    name, n = pricing.import_file(cfg, a.model)
    _reprice(cfg, f"read {n:,} models into {name}")


def _set_price(a, cfg):
    entry = {k: v for k, v in (("input", a.input), ("output", a.output), ("cache_read", a.cache_read)) if v is not None}
    if not {"input", "output"} <= entry.keys():
        fail("give at least --input and --output ($ per million tokens)")
    if not pricing.checked({"models": {a.model: entry}})["models"]:
        fail("a price is dollars per million tokens, 0 or more")
    _keep(cfg, "overrides", a.model, entry)
    _reprice(cfg, f"override {a.model} = {entry}")


def _unset_price(a, cfg):
    _keep(cfg, "overrides", a.model, None)
    _reprice(cfg, f"removed override {a.model}")


def _alias_price(a, cfg):
    if not a.target:
        fail("name both: pt prices alias INTERNAL-NAME PUBLIC-MODEL")
    _keep(cfg, "aliases", a.model, a.target)
    _reprice(cfg, f"{a.model} is now priced as {a.target}")


def _show_prices(a, cfg):
    lists = cfg.get("pricing.endpoints") or []
    out.print("[bold]price sources[/] (merged in order; later wins):  " +
              " → ".join(["bundled", *(safe(e.get("name") or e["url"]) for e in lists if e.get("enabled", True)), "your overrides"]))
    if cfg.get("privacy.offline"):
        out.print(f"[dim]Offline, so nothing is fetched. Download the list on any computer and bring it over:\n  {pricing.LITELLM_PRICES}\n  pt prices import FILE[/]")
    for e in lists:
        out.print(f"  {safe(e.get('name'))}: {safe(e.get('url') or 'a file you imported')} ({safe(e.get('format'))})" + ("" if e.get("enabled", True) else " \\[disabled]"))
    cmd_models(a, cfg)


def cmd_prices(a, cfg):
    needs = {"import": "give the file: pt prices import prices.json", "set": "name the model: pt prices set MODEL --input 3 --output 15",
             "unset": "name the model: pt prices unset MODEL", "alias": "name both: pt prices alias INTERNAL-NAME PUBLIC-MODEL"}
    if a.action in needs and not a.model:
        fail(needs[a.action])
    {"show": _show_prices, "update": _update_prices, "import": _import_prices, "set": _set_price, "unset": _unset_price, "alias": _alias_price}[a.action](a, cfg)


def add(command):
    s = command("sources", cmd_sources, "which AI tools were found and where")
    s.add_argument("--json", action="store_true")
    command("doctor", cmd_doctor, "check the install")
    s = command("setup", cmd_setup, "add the optional Claude Code hook (asks first) and scheduled collection")
    s.add_argument("--schedule", type=int, nargs="?", const=30, metavar="MINUTES", help="collect automatically every N minutes (default 30)")
    s.add_argument("--no-schedule", action="store_true")
    s.add_argument("--no-hook", action="store_true", help="leave Claude Code's settings alone")
    s.add_argument("--yes", "-y", action="store_true", help="add the hook without asking")
    s.add_argument("--handle", help="your public name on cards and posters")
    s.add_argument("--uninstall", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s = command("update", cmd_update, "look for a newer version and install it (asks first)")
    s.add_argument("--check", action="store_true", help="only look")
    s = command("config", cmd_config, "show or change settings")
    s.add_argument("action", nargs="?", choices=["show", "path", "get", "set"], default="show")
    s.add_argument("key", nargs="?")
    s.add_argument("value", nargs="?")
    s = command("prices", cmd_prices, "price sources, models in use, overrides")
    s.add_argument("action", nargs="?", choices=["show", "update", "import", "set", "unset", "alias"], default="show")
    s.add_argument("model", nargs="?")
    s.add_argument("target", nargs="?", help="alias: model id to price it as")
    s.add_argument("--input", type=float)
    s.add_argument("--output", type=float)
    s.add_argument("--cache-read", type=float)
