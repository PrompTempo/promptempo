"""`pt privacy`: what's stored and sent, presets, and deleting it all."""
from __future__ import annotations

import json
import shutil
import sys

from .. import db, paths, privacy
from ..text import plain
from .output import fail, out, safe, table


def _log(verbose: bool) -> None:
    from ..cloud import client
    rows = client.sent(50)
    for r in rows:
        status = "accepted" if r["status"] == 200 else "refused" if r["status"] else "no answer"
        out.print(f"{safe(r['at'])}  {safe(r['server'])}{safe(r['path'])}  {status}")
        if verbose:
            print(plain(json.dumps(r["sent"], ensure_ascii=False)))
    out.print(f"[dim]{'the exact contents: pt privacy log -v' if rows else 'nothing has been sent to a Promptempo site from this computer'}[/]")


def _wipe(cfg, yes: bool) -> None:
    if cfg.get("account.mode") == "cloud":
        fail("you're signed in, and the key for that would be deleted too. Run `pt logout` first")
    d = paths.data_dir()
    gone = [f for pattern in ("promptempo.db*", "sent.jsonl", "auth.jsonl", "price-cache", "keys") for f in d.glob(pattern)]
    if not gone:
        out.print("nothing to delete")
        return
    out.print(f"This deletes your stored history in {safe(d)}: " + ", ".join(sorted(f.name for f in gone)) +
              "\nYour AI tools keep their own logs, but days they've already dropped can't be brought back. Settings stay.")
    if not yes:
        if not sys.stdin.isatty():
            fail("run this in a terminal to confirm, or add --yes")
        if input("Type delete to go on: ").strip() != "delete":
            out.print("nothing deleted")
            return
    for f in gone:
        shutil.rmtree(f) if f.is_dir() and not f.is_symlink() else f.unlink()
    out.print("deleted")


def _set(cfg, name: str | None, value: str | None) -> None:
    key, value = privacy.key_of(name), (value or "").lower()
    if not key or not value:
        fail(f"choose a setting ({', '.join(k.removeprefix('store_') for k in privacy.EXPLAIN)}) and a value")
    if key == "keep_names_days":
        if value != "off" and not value.isdecimal():
            fail("give a number of days, or off")
        cfg.set("privacy.keep_names_days", int(value) or None if value != "off" else None)
    elif value not in ("on", "off", "yes", "no", "true", "false", "1", "0"):
        fail("say on or off")
    else:
        cfg.set(f"privacy.{key}", value in ("on", "yes", "true", "1"))


def _preset(cfg, name: str | None) -> None:
    if name not in privacy.PRESETS:
        fail(f"choose one of {', '.join(privacy.PRESETS)}")
    for k, v in privacy.PRESETS[name].items():
        cfg.set(f"privacy.{k}", v)


def _apply(cfg) -> None:
    cfg.save()
    con = db.connect()
    done = {k: v for k, v in privacy.scrub(con, cfg).items() if v}
    con.close()
    if done:
        out.print("removed from what was stored: " + ", ".join(f"{v:,} {k.replace('_', ' ')}" for k, v in done.items()))


def _show(cfg) -> None:
    tb = table("setting", "", "what it is")
    for k, what in privacy.EXPLAIN.items():
        v = cfg.get(f"privacy.{k}")
        tb.add_row(k.removeprefix("store_"), f"{v} days" if k == "keep_names_days" and v else "[green]on[/]" if v else "[yellow]off[/]",
                   what + ("  [dim](set by your company)[/]" if cfg.locked(f"privacy.{k}") else ""))
    out.print(tb)
    out.print("[dim]Never stored: replies, more of a prompt than that one line, file contents, keys and tokens of your AI tools\n" +
              "\n".join(f"Online, {when}: {what}" for when, what in privacy.ONLINE.items()) +
              f"\nChange one: pt privacy set titles off    All at once: pt privacy preset {'|'.join(privacy.PRESETS)}\n"
              "What was sent: pt privacy log    Delete everything: pt privacy wipe[/]")


def cmd_privacy(a, cfg):
    if a.action == "log":
        return _log(a.verbose)
    if a.action == "wipe":
        return _wipe(cfg, a.yes)
    if a.action == "set":
        _set(cfg, a.key, a.value)
    elif a.action == "preset":
        _preset(cfg, a.key)
    if a.action != "show":
        _apply(cfg)
    _show(cfg)


def add(command):
    s = command("privacy", cmd_privacy, "what's stored and sent, presets, and deleting it all")
    s.add_argument("action", nargs="?", choices=["show", "set", "preset", "log", "wipe"], default="show")
    s.add_argument("key", nargs="?")
    s.add_argument("value", nargs="?")
    s.add_argument("--verbose", "-v", action="store_true")
    s.add_argument("--yes", "-y", action="store_true")
