"""Command line interface: `promptempo` / `pt`. Each module here holds a group of commands and adds its own parsers."""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

from .. import __version__, brand
from ..config import Config
from . import account, app, company, output, privacy, show, system, usage


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="pt", description=f"{brand.DISPLAY}: {brand.TAGLINE[0].lower()}{brand.TAGLINE[1:]}. Run with no command to collect and show totals.")
    ap.add_argument("--version", action="version", version=f"{brand.NAME} {__version__}")
    sub = ap.add_subparsers(dest="cmd", metavar="command")

    def command(name, fn, help):
        p = sub.add_parser(name, help=help)
        p.set_defaults(fn=fn)
        return p

    for group in (usage, app, show, account, company, privacy, system):
        group.add(command)
    return ap


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")        # on Windows, `pt sessions > file` may know only 256 characters
    a = build_parser().parse_args(argv)
    try:
        getattr(a, "fn", usage.cmd_default)(a, Config())
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:             # `pt sessions | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (ValueError, OSError, sqlite3.Error) as e:
        output.fail(e)
