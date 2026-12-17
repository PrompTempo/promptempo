"""How things are written for people: money, big numbers, names, and text from elsewhere made safe to show."""
from __future__ import annotations

import re

# Terminal escape sequences, then control characters, the invisible ones that reorder or hide text, and broken halves of
# characters. Joiners stay: several scripts and many emoji need them.
ESCAPES = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b.?")
HIDDEN = re.compile("[\x00-\x1f\x7f-\x9f\u200b\u200e\u200f\u2028-\u202e\u2060-\u2069\ufeff\ud800-\udfff]")


def plain(value) -> str:
    """Text from a log, a file or a server as one harmless line: no escape sequences, control or hidden characters."""
    s = re.sub(r"[\t\r\n]+", " ", str(value))
    return HIDDEN.sub("", ESCAPES.sub("", s)) if HIDDEN.search(s) else s


def csv_cell(value):
    """Spreadsheets run cells that start like a formula, so text that does gets a quote in front."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def compact(v) -> str:
    v = v or 0
    for div, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if v >= div:
            s = v / div
            return (f"{s:.0f}" if s >= 100 else f"{s:.1f}".removesuffix(".0")) + suffix
    return f"{v:,.0f}"


def money(v) -> str:
    """Dollars at a glance: $3.20, $412, $12.3K."""
    v = v or 0
    return "$" + (compact(v) if v >= 10_000 else f"{v:,.0f}" if v >= 100 else f"{v:,.2f}")


def cents(v) -> str:
    """Dollars to the cent, for tables that add up."""
    return f"${v or 0:,.2f}"


def size(n) -> str:
    """Bytes."""
    n = n or 0
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:,.0f} B" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:,.1f} GB"


def span(seconds) -> str:
    s = int(seconds)
    return f"{s}s" if s < 90 else f"{s // 60} min" if s < 5400 else f"{s // 3600}h {s % 3600 // 60}m" if s < 172800 else f"{s // 86400} days"


def model_label(model: str | None) -> str:
    """'claude-opus-5-5' -> 'Opus 5.5'. Other ids stay as they are."""
    if not model:
        return "Unknown"
    m = re.match(r"claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d+))?$", model)
    if m:
        minor = m.group(3)
        return f"{m.group(1).title()} {m.group(2)}{'.' + minor if minor and len(minor) < 3 else ''}"
    return "Unrecorded model" if model.startswith("unknown-") else model


def call_label(name: str) -> str:
    """'mcp__server__tool' -> 'server: tool', so the tools of one MCP server group readably."""
    parts = name.split("__")
    return f"{parts[1]}: {'__'.join(parts[2:])}" if parts[0] == "mcp" and len(parts) > 2 else name
