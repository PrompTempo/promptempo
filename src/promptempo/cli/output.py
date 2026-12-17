"""What the commands share: the two consoles, tables, questions, and text from logs or a server made safe to print."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import NoReturn

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from ..text import plain

out = Console(highlight=False, emoji=False)
err = Console(stderr=True, highlight=False, emoji=False)


def safe(value) -> str:
    """Text that isn't ours, for use between [markup]."""
    return escape(plain(value))


def fail(message) -> NoReturn:
    err.print("[red]error:[/] " + "\n".join(safe(line) for line in str(message).splitlines()))
    sys.exit(1)


def show_json(value) -> None:
    print(json.dumps(value, indent=2))


def table(*heads: str, **kw) -> Table:
    """A plain table. A heading that starts with > is aligned right."""
    t = Table(**{"box": box.SIMPLE, "header_style": "dim", "title_justify": "left", **kw})
    for h in heads:
        t.add_column(h.removeprefix(">"), justify="right" if h.startswith(">") else "left")
    return t


def sure(question: str, yes: bool = False) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        fail("run this in a terminal to confirm, or add --yes")
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


def write(file: str | Path, data: bytes | str) -> Path:
    """Save what was made where the person asked for it."""
    file = Path(file).expanduser()
    file.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    return file
