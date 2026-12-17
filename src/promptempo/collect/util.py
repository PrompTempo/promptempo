"""Small parsing helpers shared by the adapters."""
from __future__ import annotations

import datetime as dt
import glob
import io
import json
import os
import re
from pathlib import Path
from urllib.parse import unquote

from ..paths import HOME, SYSTEM
from ..text import plain


def iso_ts(s) -> float | None:
    """ISO-8601 string (any fraction length, Z or offset) -> epoch seconds."""
    if not s or not isinstance(s, str):
        return None
    s = s.strip().replace(" ", "T", 1).replace("Z", "+00:00")
    s = re.sub(r"\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), s, count=1)         # Python 3.10 takes 3 or 6 digits only
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.timestamp()


def any_ts(v) -> float | None:
    """Epoch seconds or milliseconds (number or numeric string), or ISO string."""
    if v is None:
        return None
    if isinstance(v, str) and not v.replace(".", "", 1).isdigit():
        return iso_ts(v)
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f / 1000 if f > 1e11 else f


# Folders people keep projects in, dropped from the front of a name: Desktop or Documents, then "projects"
# (also with a year in front, like "2026 Projects"), "src", "code" or "dev".
_KEPT_IN = r"^(?:(?:Desktop|Documents)SEP)?(?:(?:(?:20)?(?:\d\d)?[-_ ]?[Pp]rojects|Programming|src|code|dev)SEP)?"


def strip_parents(p: str, sep=r"[/\\]") -> str:
    return re.sub(_KEPT_IN.replace("SEP", sep), "", p, count=1) or p


def _plain_path(p) -> str:
    """'file:///home/me/My%20App' -> '/home/me/My App', and 'file:///c%3A/App' -> 'c:/App'."""
    p = str(p)
    return re.sub(r"^/(?=[A-Za-z]:)", "", unquote(p[7:])) if p.startswith("file://") else p


def _same(p: str) -> str:
    """For comparing paths: Windows takes either slash and any case."""
    return p.replace("\\", "/").lower() if SYSTEM == "Windows" else p


def clean_project(p) -> str | None:
    """'/home/me/Desktop/projects/Foo' or 'file:///...' -> 'Foo'-style short name. A home folder's path holds your user name,
    so it's cut off."""
    if not p:
        return None
    p = _plain_path(p).rstrip("/\\")
    home = str(HOME)
    if _same(p) == _same(home) or _same(p).startswith(_same(home).rstrip("/") + "/"):
        p = strip_parents(p[len(home):].strip("/\\"))
    elif p.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:[\\/]", p):
        p = re.split(r"[\\/]", p)[-1] or p      # outside home: the folder name is the project
    return p or "~ (home)"


def full_path(p: str | None) -> str | None:
    if not p:
        return None
    return _plain_path(p)


def first_line(text: str, n: int = 60) -> str | None:
    """The only thing kept of what you type: for a tool that gives its sessions no title, the beginning of a prompt, so you
    recognise the session in your list. It stays on this computer; `pt privacy set titles off` stops it and removes them."""
    for ln in (text or "").splitlines():
        if ln.strip():
            return ln.strip()[:n]
    return None


# ---- protobuf wire format (Antigravity) --------------------------------------

def _varint(b: bytes, p: int):
    r = 0
    for s in range(0, 70, 7):       # ten bytes is as long as a 64-bit number gets
        x = b[p]
        p += 1
        r |= (x & 0x7F) << s
        if not x & 0x80:
            return r, p
    raise IndexError


def pb(b: bytes):
    """Yield (field, wire, value) for one protobuf message level; stops quietly on malformed input."""
    p, n = 0, len(b or b"")
    try:
        while p < n:
            t, p = _varint(b, p)
            w, f = t & 7, t >> 3
            if w == 0:
                v, p = _varint(b, p)
            elif w == 2:
                ln, p = _varint(b, p)
                v, p = b[p:p + ln], p + ln
            elif w == 1:
                v, p = b[p:p + 8], p + 8
            elif w == 5:
                v, p = b[p:p + 4], p + 4
            else:
                return
            yield f, w, v
    except IndexError:
        return


def parsed(b):
    """JSON from bytes or text, or None."""
    try:
        return json.loads(b)
    except (ValueError, TypeError, RecursionError):
        return None


def obj(b) -> dict | None:
    """A JSON object from bytes or text, or None."""
    d = parsed(b)
    return d if isinstance(d, dict) else None


def dicts(v) -> list[dict]:
    """The objects in a list, whatever else is in it or instead of it."""
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def matches(root, *pattern: str) -> list[str]:
    """The files under `root` that fit. Only `pattern` can have * in it: a folder really can be called "[work]"."""
    return glob.glob(os.path.join(glob.escape(str(root)), *pattern), recursive=True)


def read_small(p) -> bytes:
    """A little file next to the logs, such as a list of folders. Empty if it isn't there."""
    try:
        if os.path.isfile(p) and os.path.getsize(p) < 64 << 20:
            with open(p, "rb") as f:
                return f.read()
    except (OSError, ValueError):
        pass
    return b""


def sub(d, *keys) -> dict:
    """Nested dict lookup that never fails: sub(d, 'a', 'b') -> {} when anything is missing."""
    for k in keys:
        d = d.get(k) if isinstance(d, dict) else None
    return d if isinstance(d, dict) else {}


def text_of(content, types=("text", "input_text", "output_text", None)) -> str:
    """Text of a message: a string, or a list of blocks with a text field."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(b if isinstance(b, str) else b.get("text") or "" for b in content
                     if isinstance(b, str) or (isinstance(b, dict) and b.get("type") in types and isinstance(b.get("text"), str)))


def bare_model(m: str | None) -> str | None:
    """'anthropic/claude-x' -> 'claude-x'."""
    return m.rsplit("/", 1)[-1] if m else m


UNPACKED = 1 << 30           # the most one compressed log may grow to


def unzstd(b: bytes) -> bytes | None:
    """Decompress zstd, or None when no decoder is installed. ValueError if it's broken or grows out of hand."""
    try:
        from compression import zstd            # Python 3.14+
        failed, reader = zstd.ZstdError, lambda f: zstd.ZstdFile(f)
    except ImportError:
        try:
            import zstandard
        except ImportError:
            return None
        failed, reader = zstandard.ZstdError, lambda f: zstandard.ZstdDecompressor().stream_reader(f, read_across_frames=True)
    out = bytearray()
    try:
        with reader(io.BytesIO(b)) as r:
            while part := r.read(1 << 20):
                out += part
                if len(out) > UNPACKED:
                    raise ValueError("unpacks to too much")
    except (failed, EOFError) as e:
        raise ValueError("broken zstd data") from e
    return bytes(out)


def in_home(p) -> bool:
    """Only look inside the home folder when a path comes from another tool's records: anything else may be
    a network share, where a simple check can hang."""
    try:
        return Path(os.path.normpath(p)).is_relative_to(HOME)
    except (TypeError, ValueError):
        return False


# ---- values as a tool wrote them, made safe to store ------------------------------------

def num(v) -> int:
    """A count: 0 for anything that isn't one, never negative or absurd."""
    try:
        return min(max(int(v or 0), 0), 10 ** 15)
    except (TypeError, ValueError, OverflowError):
        return 0


def when(ts) -> float | None:
    """A time between 2000 and 2100, or None."""
    return float(ts) if isinstance(ts, (int, float)) and 946_684_800 <= ts < 4_102_444_800 else None


def word(v, most: int = 200) -> str | None:
    """Text as one clean line, or None."""
    return plain(v)[:most].strip() or None if isinstance(v, (str, int, float)) and v != "" else None
