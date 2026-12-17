"""What `pt setup` writes, on every system, with the system's own tools replaced by fakes."""
import plistlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from promptempo import paths
from promptempo.setup import hook, schedule


@pytest.fixture
def ran(home, monkeypatch):
    """Every command that would have been run. ran.code is what they answer."""
    class Ran(list):
        code = 0
    log = Ran()
    monkeypatch.setattr(schedule, "subprocess", SimpleNamespace(
        run=lambda argv, **k: log.append(list(argv)) or SimpleNamespace(returncode=log.code, stdout="", stderr="it said no"), list2cmdline=subprocess.list2cmdline))
    return log


def test_systemd(ran, home, monkeypatch):
    monkeypatch.setattr(sys, "executable", 'my "100%" $HOME python')
    assert schedule.status() == "not installed"
    said = schedule.schedule(45)
    d = home / ".config/systemd/user"
    service, timer = (d / "promptempo-collect.service").read_text(), (d / "promptempo-collect.timer").read_text()
    assert 'ExecStart="my \\"100%%\\" $$HOME python" -m promptempo collect --quiet\n' in service
    assert "OnUnitActiveSec=45min" in timer
    assert ran == [["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", "promptempo-collect.timer"]]
    assert len(said) == 4 and schedule.status() == "installed"
    ran.code = 3
    assert schedule.status() == "off"
    assert "failed (3): it said no" in "\n".join(schedule.schedule(45))
    ran.code = 0
    schedule.schedule(uninstall=True)
    assert not list(d.iterdir()) and schedule.schedule(uninstall=True) == []


def test_launchd(ran, home, monkeypatch):
    monkeypatch.setattr(paths, "SYSTEM", "Darwin")
    monkeypatch.setattr(schedule.os, "getuid", lambda: 501, raising=False)
    monkeypatch.setattr(sys, "executable", "a & b <python>")
    schedule.schedule(30)
    f = home / "Library/LaunchAgents/dev.promptempo.collect.plist"
    d = plistlib.loads(f.read_bytes())
    assert d["ProgramArguments"] == ["a & b <python>", "-m", "promptempo", "collect", "--quiet"] and d["StartInterval"] == 1800
    schedule.schedule(60)           # changing the pace: the old one has to go first
    schedule.schedule(uninstall=True)
    assert [c[1] for c in ran] == ["bootstrap", "bootout", "bootstrap", "bootout"] and not f.exists()


def test_windows(ran, monkeypatch):
    monkeypatch.setattr(paths, "SYSTEM", "Windows")
    monkeypatch.setattr(sys, "executable", "My Python.exe")
    schedule.schedule(30)
    assert ran[0] == ["schtasks", "/Create", "/SC", "MINUTE", "/MO", "30", "/TN", "Promptempo\\Collect", "/TR", '"My Python.exe" -m promptempo collect --quiet', "/F"]
    schedule.schedule(uninstall=True)
    assert ran[-1] == ["schtasks", "/Delete", "/TN", "Promptempo\\Collect", "/F"]


def test_looking_first_changes_nothing(ran, home):
    said = schedule.schedule(30, dry_run=True) + hook.install(dry_run=True)
    assert len(said) == 5 and ran == [] and not (home / ".config/systemd").exists() and not (home / ".claude/settings.json").exists()


@pytest.mark.parametrize("minutes", [0, -5, 1440, 10 ** 9])
def test_odd_paces(ran, minutes):
    with pytest.raises(ValueError):
        schedule.schedule(minutes)
