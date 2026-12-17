"""Static exports: a single self-contained HTML dashboard, JSON payload, CSV tables.

These are for you. They hold everything the dashboard shows: titles, project names and folders, the names you gave your
accounts, this computer's name and exact times. Nothing sends them, but whoever you give one to can read all of that.
"""
from __future__ import annotations

import csv
import io
import json
import re
from importlib import resources
from pathlib import Path
from urllib.parse import quote, urlsplit

from .. import paths
from ..text import csv_cell
from .security import EXPORT_RULES

MARKER = "<!--PT_DATA-->"
TABLES = {"usage", "msgs", "toolcalls", "sessions", "runs", "daily", "monthly", "prompts_daily", "by_model", "session_summary", "tool_calls_daily", "run_log"}


def web_root() -> Path:
    return Path(str(resources.files("promptempo").joinpath("web")))


def web_built() -> bool:
    return (web_root() / "index.html").exists()


def _for_a_file(payload: dict) -> str:
    """The data as it goes into a file that may be passed on: without the company workspace, the publishing setup,
    anything secret in a price list's address, or the home folder's path, which holds the person's user name."""
    lists = [{**e, "url": _bare(e.get("url"))} for e in payload["pricing"]["endpoints"] or []]
    data = {**payload, "account": {"mode": "local", "server": None, "since": None, "org": None}, "sync": {}, "pricing": {**payload["pricing"], "endpoints": lists},
            "share": {"include": payload["share"]["include"], "handle": None, "endpoint": None, "published": None, "agreed": None}}
    text = json.dumps(data, separators=(",", ":"))
    text = _home().sub("~", text)
    return text.replace("<", "\\u003c")           # no title can end the script it sits in


def _home() -> re.Pattern:
    """The home folder's path in JSON, also the way Windows and VS Code write it: either slash, any case, %20 and %3A."""
    def part(name: str) -> str:
        ways = {json.dumps(name)[1:-1], name, quote(name), quote(name, safe="")}
        return "(?:" + "|".join(re.escape(w) for w in sorted(ways)) + ")"
    parts = [part(p) if p else "" for p in re.split(r"[\\/]", str(paths.HOME))]
    return re.compile(r"(?:\\\\|/)".join(parts) + r"(?![\w.-])", 0 if paths.SYSTEM == "Linux" else re.IGNORECASE)


def _bare(url) -> str | None:
    try:
        u = urlsplit(url)
        return f"{u.scheme}://{u.hostname}{u.path}" if url else None
    except (ValueError, TypeError, AttributeError):
        return None


def html(payload: dict) -> str:
    """Inline the built app's JS and CSS plus the data into one HTML file that works offline."""
    root = web_root()
    page = (root / "index.html").read_text(encoding="utf-8")
    if MARKER not in page:
        raise RuntimeError("web build is missing the <!--PT_DATA--> marker")

    def inline(tag: str):
        def swap(m):
            body = (root / m.group(1).removeprefix("./")).read_text(encoding="utf-8")
            return f"<{tag}>" + body.replace(f"</{tag}", f"<\\/{tag}") + f"</{tag}>"
        return swap

    # the app waits for DOMContentLoaded, so a plain inline script behaves like the deferred original
    page = re.sub(r'<script\b[^>]*\bsrc="((?:\./)?assets/[^"]+\.js)"[^>]*></script>', inline("script"), page)
    page = re.sub(r'<link\b[^>]*rel="stylesheet"[^>]*href="((?:\./)?assets/[^"]+\.css)"[^>]*>', inline("style"), page)
    # the bundled fonts are served by `pt ui`; an exported file can't reach them, so use system fonts
    page = re.sub(r"<style>\s*@font-face[\s\S]*?</style>", "", page, count=1)
    page = page.replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{EXPORT_RULES}">', 1)
    return page.replace(MARKER, f'<script>window.__PT_DATA__={_for_a_file(payload)};window.__PT_MODE__="static";</script>', 1)


def table_csv(con, table: str) -> str:
    if table not in TABLES:
        raise ValueError(f"unknown table {table!r}; choose from {', '.join(sorted(TABLES))}")
    cur = con.execute(f"SELECT * FROM {table}")
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([d[0] for d in cur.description])
    w.writerows([csv_cell(v) for v in row] for row in cur)
    return buf.getvalue()
