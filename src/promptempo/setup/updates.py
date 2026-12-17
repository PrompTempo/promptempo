"""Is there a newer version, and how to get it. Nothing here runs unless somebody asks.

Looking asks PyPI for the list of released versions, through the same online and offline switch as everything else.
Installing runs pip, only for the exact version PyPI listed, and only where pip is the right tool: a pipx, uv or
editable install gets its own command shown instead.

A build that still carries pyproject.toml's "do not upload" classifier is from before the first release. The name on PyPI
isn't known to be ours then, so such a build never asks PyPI and never installs. Releasing removes the classifier,
and that is the only switch.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import re
import subprocess
import sys
import sysconfig
from importlib import metadata
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .. import __version__, net, paths
from ..brand import DISPLAY, NAME
from ..config import Config
from .schedule import quoted

URL = f"https://pypi.org/pypi/{NAME}/json"
UNRELEASED = "Private :: Do Not Upload"
VERSION = re.compile(r"[0-9]{1,6}(\.[0-9]{1,6}){1,3}")
RULE = re.compile(r"(>=|<=|>|<|==|!=|~=)\s*([0-9]{1,6}(?:\.[0-9]{1,6}){0,2})(\.\*)?")


class UpdateError(ValueError):
    """Looking or installing didn't work; the text says why."""


def _dist() -> metadata.Distribution | None:
    try:
        return metadata.distribution(NAME)
    except metadata.PackageNotFoundError:
        return None


def released() -> bool:
    d = _dist()
    return d is not None and bool(VERSION.fullmatch(__version__)) and UNRELEASED not in (d.metadata.get_all("Classifier") or [])


# ---- which version ---------------------------------------------------------------------------

def _numbers(version: str, n: int = 4) -> tuple[int, ...]:
    parts = [int(p) for p in version.split(".")]
    return tuple(parts + [0] * (n - len(parts)))


def _fits(rules, python: tuple[int, ...] | None = None) -> bool:
    """Whether a requires-python allows this Python. Anything unfamiliar counts as no."""
    mine = tuple(python or sys.version_info[:3])
    for rule in str(rules).split(",") if rules else ():
        m = RULE.fullmatch(rule.strip())
        if not m:
            return False
        op, text, star = m.groups()
        n, want = text.count(".") + 1, _numbers(text, 3)
        same = mine[:n] == want[:n] if star else mine == want
        ok = {"==": same, "!=": not same, ">=": mine >= want, "<=": mine <= want, ">": mine > want, "<": mine < want,
              "~=": mine >= want and n > 1 and mine[:n - 1] == want[:n - 1]}[op]
        if not ok or (star and op not in ("==", "!=")):
            return False
    return True


def _newest(doc) -> str | None:
    """The highest finished version in PyPI's answer that can be installed here. Pre-releases, withdrawn versions and
    anything that isn't plainly a version number are passed over."""
    found = [v for v, files in doc["releases"].items() if VERSION.fullmatch(v) and
             any(not f.get("yanked") and _fits(f.get("requires_python")) for f in files)]
    return max(found, key=_numbers, default=None)


def newer(cfg: Config) -> str | None:
    """Ask PyPI. The newest version if it's newer than this one, else None."""
    if not released():
        raise UpdateError(status(cfg)["text"])
    cfg.allow("updates")
    try:
        got = net.fetch(URL, timeout=15)
    except net.NetError as e:
        raise UpdateError(f"can't reach PyPI: {e}") from e
    if got.status != 200:
        raise UpdateError("PyPI doesn't know this package" if got.status == 404 else f"PyPI answered with an error ({got.status})")
    try:
        newest = _newest(json.loads(got.body))
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise UpdateError("PyPI's answer makes no sense") from None
    return newest if newest and _numbers(newest) > _numbers(__version__) else None


# ---- how to install it -----------------------------------------------------------------------

def _source() -> str | None:
    """The source folder, for an install that is only a link to one."""
    d = _dist()
    try:
        doc = json.loads((d and d.read_text("direct_url.json")) or "{}")
        return re.sub(r"^/(?=[A-Za-z]:)", "", unquote(urlsplit(doc["url"]).path)) if doc["dir_info"]["editable"] else None
    except (ValueError, KeyError, TypeError):
        return None


def how() -> tuple[str, bool]:
    """(the command that updates this install, whether `pt update` can run pip itself)."""
    env = Path(sys.prefix)
    if source := _source():
        return quoted(["git", "-C", source, "pull"]), False
    if (env / "uv-receipt.toml").exists():              # `uv tool upgrade` stays on the file it was installed from
        return f"uv tool install --force --upgrade {NAME}", False
    if (env / "pipx_metadata.json").exists():           # and so does `pipx upgrade`
        return f"pipx install --force {NAME}", False
    if sys.prefix == sys.base_prefix and Path(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED").exists():
        return f"pipx install --force {NAME}", False
    python = quoted([sys.executable or "python3"])
    if not sys.executable or not importlib.util.find_spec("pip"):
        return f"uv pip install --python {python} --upgrade {NAME}", False
    return f"{python} -m pip install --upgrade {NAME}", True


def install(version: str, capture: bool = False) -> str:
    """Run pip for exactly this version. Its output goes to the terminal, or comes back with capture."""
    if not released() or not VERSION.fullmatch(version) or not how()[1]:
        raise UpdateError("this install can't be updated from here")
    piped = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT} if capture else {}
    ours = paths.ensure_private_dir(paths.data_dir())           # `-m pip` looks in the current folder first, and that can be anybody's project
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", f"{NAME}=={version}"], cwd=ours, stdin=subprocess.DEVNULL, text=True, errors="replace", **piped)
    except OSError as e:
        raise UpdateError(f"pip didn't start: {e}") from e
    said = (r.stdout or "").strip()
    if r.returncode:
        raise UpdateError(f"pip failed ({r.returncode}), so {DISPLAY} wasn't updated" + (f":\n{said[-2000:]}" if said else ""))
    importlib.invalidate_caches()
    if (now := metadata.version(NAME)) != version:
        raise UpdateError(f"pip finished, but the installed version is {now}")
    return said


# ---- in words, the same in the terminal and the dashboard --------------------------------------

def status(cfg: Config) -> dict:
    """What can be said without the network. state: unreleased, offline or ready."""
    me = f"{DISPLAY} {__version__}"
    if not released():
        return {"version": __version__, "state": "unreleased", "text": f"{me} is a build from before the first release, so there's nothing to check yet"}
    off = cfg.get("privacy.offline")
    command, can = how()
    return {"version": __version__, "state": "offline" if off else "ready", "command": command, "can_install": can,
            "text": f"{me}. It may be out of date, which can't be checked while offline" if off else me}


def check(cfg: Config) -> dict:
    """status(), then PyPI's answer if it may be asked. state can also be newer or current."""
    r = status(cfg)
    if r["state"] == "ready":
        new = newer(cfg)
        r.update(state="newer" if new else "current", newest=new,
                 text=f"{DISPLAY} {new} is out. This is {__version__}" if new else f"{DISPLAY} {__version__} is the newest version")
    return r
