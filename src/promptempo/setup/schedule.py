"""Runs `pt collect --quiet` every so often. Only `pt setup --schedule` turns this on.

It uses what the system has for it, as this user and without administrator rights:
  Linux    a systemd user timer: promptempo-collect.service and .timer in ~/.config/systemd/user
  macOS    a launchd agent: dev.promptempo.collect.plist in ~/Library/LaunchAgents
  Windows  a scheduled task: Promptempo\\Collect
Anywhere else it changes nothing and prints the command for your own scheduler.

The programs started from here are systemctl, launchctl and schtasks, with the arguments written below. Every step is
shown. `pt setup --dry-run` shows them without doing them, and `pt setup --uninstall` removes all of it.

A scheduled run reads your tools' logs like `pt` does. It sends something only if you turned on sending to your company
or refreshing your profile, and downloads prices only after `pt online`.
"""
from __future__ import annotations

import os
import plistlib
import shlex
import subprocess
import sys
from pathlib import Path

from .. import paths

TIMER = "promptempo-collect"
LABEL = "dev.promptempo.collect"
TASK = r"Promptempo\Collect"


def python_cmd() -> list[str]:
    exe = sys.executable
    if paths.SYSTEM == "Windows" and exe.lower().endswith("python.exe"):
        w = exe[:-10] + "pythonw.exe"           # no console window for scheduled runs
        exe = w if os.path.exists(w) else exe
    return [exe]


def quoted(parts: list[str]) -> str:
    return subprocess.list2cmdline(parts) if paths.SYSTEM == "Windows" else shlex.join(parts)


def schedule(minutes: int = 30, dry_run: bool = False, uninstall: bool = False) -> list[str]:
    if not 1 <= minutes <= 1439:
        raise ValueError("collect every 1 to 1439 minutes")
    cmd = [*python_cmd(), "-m", "promptempo", "collect", "--quiet"]
    how = {"Linux": _systemd, "Darwin": _launchd, "Windows": _schtasks}.get(paths.SYSTEM)
    if not how:
        return [f"no scheduler support for {paths.SYSTEM}; run `{quoted(cmd)}` from cron"]
    do = _Actions(dry_run)
    how(do, cmd, minutes, uninstall)
    return do.log


def status() -> str:
    """"installed", "not installed", "off" (it's there but not running) or "unknown"."""
    try:
        if paths.SYSTEM == "Linux":
            if not _units()[1].exists():
                return "not installed"
            return "installed" if _works(["systemctl", "--user", "is-active", f"{TIMER}.timer"]) else "off"
        if paths.SYSTEM == "Darwin":
            return "installed" if _plist().exists() else "not installed"
        if paths.SYSTEM == "Windows":
            return "installed" if _works(["schtasks", "/Query", "/TN", TASK]) else "not installed"
    except OSError:
        pass
    return "unknown"


def _works(argv: list[str]) -> bool:
    return subprocess.run(argv, capture_output=True, text=True).returncode == 0


class _Actions:
    """Does each step, or only writes it down."""

    def __init__(self, dry_run: bool):
        self.dry_run, self.log = dry_run, []

    def run(self, *argv: str) -> None:
        self.log.append("run: " + quoted(list(argv)))
        if self.dry_run:
            return
        try:
            r = subprocess.run(argv, capture_output=True, text=True)
        except OSError as e:
            self.log.append(f"  failed: {e}")
            return
        if r.returncode:
            self.log.append(f"  failed ({r.returncode}): {(r.stderr or r.stdout).strip()}")

    def write(self, f: Path, data: bytes) -> None:
        self.log.append(f"write {f}")
        if not self.dry_run:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)

    def delete(self, f: Path) -> None:
        self.log.append(f"delete {f}")
        if not self.dry_run:
            f.unlink(missing_ok=True)


# ---- Linux ---------------------------------------------------------------------------------

def _units() -> tuple[Path, Path]:
    d = Path(os.environ.get("XDG_CONFIG_HOME") or paths.HOME / ".config") / "systemd" / "user"
    return d / f"{TIMER}.service", d / f"{TIMER}.timer"


def _exec_start(cmd: list[str]) -> str:
    """systemd has its own quoting: % starts a specifier and $ a variable, also inside quotes."""
    esc = lambda p: p.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$")
    return " ".join(f'"{esc(p)}"' if any(c in p for c in " \t\"'\\;%$") else p for p in cmd)


def _systemd(do: _Actions, cmd: list[str], minutes: int, uninstall: bool) -> None:
    svc, tmr = _units()
    if uninstall:
        if svc.exists() or tmr.exists():
            do.run("systemctl", "--user", "disable", "--now", f"{TIMER}.timer")
            do.delete(svc)
            do.delete(tmr)
            do.run("systemctl", "--user", "daemon-reload")
        return
    do.write(svc, f"[Unit]\nDescription=Promptempo: collect AI tool usage\n\n[Service]\nType=oneshot\nExecStart={_exec_start(cmd)}\nNice=10\n".encode())
    do.write(tmr, (f"[Unit]\nDescription=Promptempo: collect every {minutes} minutes\n\n[Timer]\nOnBootSec=5min\n"
                   f"OnUnitActiveSec={minutes}min\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n").encode())
    do.run("systemctl", "--user", "daemon-reload")
    do.run("systemctl", "--user", "enable", "--now", f"{TIMER}.timer")


# ---- macOS ---------------------------------------------------------------------------------

def _plist() -> Path:
    return paths.HOME / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _launchd(do: _Actions, cmd: list[str], minutes: int, uninstall: bool) -> None:
    f, user = _plist(), f"gui/{os.getuid()}"
    was = f.exists()
    if was:                         # an agent that's already loaded has to go first, or the new one is refused
        do.run("launchctl", "bootout", user, str(f))
    if not uninstall:
        do.write(f, plistlib.dumps({"Label": LABEL, "ProgramArguments": cmd, "StartInterval": minutes * 60, "RunAtLoad": True, "Nice": 10}))
        do.run("launchctl", "bootstrap", user, str(f))
    elif was:
        do.delete(f)


# ---- Windows ---------------------------------------------------------------------------------

def _schtasks(do: _Actions, cmd: list[str], minutes: int, uninstall: bool) -> None:
    if not uninstall:
        do.run("schtasks", "/Create", "/SC", "MINUTE", "/MO", str(minutes), "/TN", TASK, "/TR", quoted(cmd), "/F")
    elif status() == "installed":
        do.run("schtasks", "/Delete", "/TN", TASK, "/F")
