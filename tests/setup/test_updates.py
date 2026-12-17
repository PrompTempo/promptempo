"""`pt update` against a made-up PyPI and a made-up pip. Nothing here reaches the real ones."""
import json
import sys
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace

import pytest

from promptempo import __version__, cli, managed, net, paths
from promptempo.config import Blocked, Config
from promptempo.setup import updates

UNRELEASED = updates.UNRELEASED
NEW = "99.1.0"


def file(python=">=3.10", yanked=False):
    return {"requires_python": python, "yanked": yanked}


class World:
    """The package as installed, what PyPI lists, and what pip did."""

    def __init__(self):
        self.classifiers, self.direct, self.version = [], None, __version__
        self.releases, self.status, self.asked, self.ran, self.pip = {}, 200, [], [], 0

    @property
    def metadata(self):             # this and read_text() are what importlib.metadata.distribution() has
        return SimpleNamespace(get_all=lambda name: self.classifiers)

    def read_text(self, name):
        return self.direct

    def fetch(self, url, **k):
        self.asked.append((url, k))
        if self.status is None:
            raise net.NetError("no route to host")
        body = self.releases if isinstance(self.releases, bytes) else json.dumps({"releases": self.releases}).encode()
        return net.Answer(self.status, {}, body)

    def run(self, argv, **k):
        self.ran.append(argv)
        self.cwd = k.get("cwd")
        if self.pip == "won't start":
            raise FileNotFoundError("python")
        if self.pip == 0:
            self.version = argv[-1].split("==")[1]
        return SimpleNamespace(returncode=self.pip or 0, stdout="pip's own words" if k.get("stdout") else None)


@pytest.fixture
def world(cfg, monkeypatch, tmp_path):
    w = World()
    monkeypatch.setattr(updates, "metadata", SimpleNamespace(distribution=lambda name: w, version=lambda name: w.version, PackageNotFoundError=metadata.PackageNotFoundError))
    monkeypatch.setattr(updates.net, "fetch", w.fetch)
    monkeypatch.setattr(updates, "subprocess", SimpleNamespace(run=w.run, PIPE=-1, STDOUT=-2, DEVNULL=-3))
    monkeypatch.setattr(updates.importlib.util, "find_spec", lambda name: True)
    w.env = tmp_path / "venv"
    w.env.mkdir()
    monkeypatch.setattr(sys, "prefix", str(w.env))
    cfg.set("privacy.offline", False)
    cfg.save()
    return w


# ---- before the first release ---------------------------------------------------------------------

def test_an_unreleased_build_never_asks_and_never_installs(world, cfg, capsys):
    """The name on PyPI may belong to a stranger until the first release."""
    world.classifiers, world.releases = [UNRELEASED], {"99.0": [file()]}
    assert updates.check(cfg)["state"] == updates.status(cfg)["state"] == "unreleased"
    with pytest.raises(updates.UpdateError):
        updates.newer(cfg)
    with pytest.raises(updates.UpdateError):
        updates.install("99.0")
    cli.main(["update"])
    assert "before the first release" in capsys.readouterr().out
    assert world.asked == world.ran == []


def test_the_classifier_is_the_only_switch():
    """The real package: it counts as released as soon as the line in pyproject.toml is gone."""
    marked = f'"{UNRELEASED}"' in (Path(__file__).resolve().parents[2] / "pyproject.toml").read_text()
    assert (UNRELEASED in metadata.metadata("promptempo").get_all("Classifier")) is marked and updates.released() is not marked


def test_a_copy_that_is_not_installed_at_all(world, cfg, monkeypatch):
    def missing(name):
        raise metadata.PackageNotFoundError(name)
    monkeypatch.setattr(updates.metadata, "distribution", missing)
    assert updates.check(cfg)["state"] == "unreleased" and world.asked == []


# ---- which version ------------------------------------------------------------------------------------

@pytest.mark.parametrize("releases, found", [
    ({}, None), ({"0.0.1": [file()]}, None), ({__version__: [file()]}, None), ({"0.0.1": [file()], NEW: [file()]}, NEW),
    ({NEW: [file(yanked=True)]}, None), ({NEW: [file(yanked="broken build"), file()]}, NEW), ({NEW: []}, None),
    ({"99.2.0rc1": [file()], "99.2.0.dev3": [file()], "99.2.0a1": [file()], "99.2.0.post1": [file()], "99.2.0+local": [file()], NEW: [file()]}, NEW),
    ({"99.0": [file()], "99.10": [file()], "99.9": [file()]}, "99.10"),
    ({NEW: [file(">=3.99")], "99.0": [file()]}, "99.0"), ({NEW: [file("nonsense")]}, None), ({NEW: [file(None)]}, NEW),
    ({"99.0 --index-url https://evil.example": [file()], "99.0;reboot": [file()], "-r evil.txt": [file()], "99.0\n": [file()], "\u0669.0": [file()], "9" * 5000 + ".0": [file()]}, None)])
def test_only_a_newer_finished_version_counts(world, cfg, releases, found):
    world.releases = releases
    r = updates.check(cfg)
    assert (r["state"], r["newest"]) == ("newer" if found else "current", found)


@pytest.mark.parametrize("rules, python, fits", [
    (">=3.10", (3, 10, 4), True), (">=3.10", (3, 9, 18), False), (">=3.10,<4", (3, 14, 0), True), (">=3.8, !=3.12.*", (3, 12, 1), False), ("~=3.10", (3, 14, 0), True),
    ("~=3.10.2", (3, 11, 0), False), ("==3.14.*", (3, 14, 2), True), ("<3.14", (3, 14, 0), False), (">3.10", (3, 10, 1), True), ("", (3, 10, 0), True), ("===3.10", (3, 10, 0), False)])
def test_requires_python(rules, python, fits):
    assert updates._fits(rules, python) is fits


@pytest.mark.parametrize("answer", [b"", b"[]", b"<html>", b'{"releases": []}', b'{"releases": {"99.0": [7]}}', b'{"releases": {"99.0": null}}', b"[" * 100_000])
def test_an_answer_that_makes_no_sense(world, cfg, answer):
    world.releases = answer
    with pytest.raises(updates.UpdateError, match="makes no sense"):
        updates.check(cfg)


@pytest.mark.parametrize("status, why", [(404, "doesn't know"), (503, r"\(503\)"), (None, "can't reach PyPI")])
def test_no_answer_at_all(world, cfg, status, why):
    world.status = status
    with pytest.raises(updates.UpdateError, match=why):
        updates.check(cfg)


def test_it_asks_one_address_and_says_nothing_else(world, cfg):
    updates.check(cfg)
    (url, more), = world.asked
    assert url == "https://pypi.org/pypi/promptempo/json" and not {"body", "headers"} & set(more)


def test_offline_there_is_only_a_hint(world, cfg, capsys):
    cfg.set("privacy.offline", True)
    cfg.save()
    r = updates.check(cfg)
    assert r["state"] == "offline" and "may be out of date" in r["text"] and r["command"].endswith("-m pip install --upgrade promptempo")
    with pytest.raises(Blocked):
        updates.newer(cfg)
    cli.main(["update"])
    said = capsys.readouterr().out
    assert __version__ in said and "pip install --upgrade promptempo" in said and world.asked == world.ran == []


def test_a_company_can_turn_it_off(world):
    managed.location().write_text('{"company": "Acme", "block": ["updates"]}')
    with pytest.raises(Blocked, match="Acme"):
        updates.check(Config())
    assert world.asked == []


# ---- installing -----------------------------------------------------------------------------------------

def test_the_right_command_for_each_kind_of_install(world, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "executable", "py")
    assert updates.how() == ("py -m pip install --upgrade promptempo", True)
    monkeypatch.setattr(updates.importlib.util, "find_spec", lambda name: None)
    assert updates.how() == ("uv pip install --python py --upgrade promptempo", False)
    (world.env / "pipx_metadata.json").write_text("{}")
    assert updates.how() == ("pipx install --force promptempo", False)
    (world.env / "uv-receipt.toml").write_text("")
    assert updates.how() == ("uv tool install --force --upgrade promptempo", False)
    world.direct = json.dumps({"url": (tmp_path / "my source").as_uri(), "dir_info": {"editable": True}})
    command, can = updates.how()
    assert command.startswith("git -C '") and command.endswith("my source' pull") and not can


def test_the_systems_own_python_is_left_to_the_system(world, monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "base_prefix", sys.prefix)
    (tmp_path / "EXTERNALLY-MANAGED").write_text("")
    monkeypatch.setattr(updates, "sysconfig", SimpleNamespace(get_path=lambda name: str(tmp_path)))
    assert updates.how() == ("pipx install --force promptempo", False)
    with pytest.raises(updates.UpdateError):
        updates.install(NEW)
    assert world.ran == []


def test_pip_gets_exactly_one_version(world):
    updates.install(NEW)
    assert world.ran == [[sys.executable, "-m", "pip", "install", f"promptempo=={NEW}"]]
    assert world.cwd == paths.data_dir()            # not the current folder, which could hold a pip of its own
    for bad in ("", "latest", "1.0 --pre", "1.0\n", "-e .", "1.0,<2"):
        with pytest.raises(updates.UpdateError):
            updates.install(bad)
    assert len(world.ran) == 1


@pytest.mark.parametrize("pip, why", [(1, "pip failed (1), so Promptempo wasn't updated:\npip's own words"), (None, f"but the installed version is {__version__}"), ("won't start", "pip didn't start")])
def test_failures_are_not_hidden(world, pip, why):
    world.pip = pip
    with pytest.raises(updates.UpdateError) as e:
        updates.install(NEW, capture=True)
    assert why in str(e.value)


@pytest.mark.parametrize("answer, check, installed", [("y", False, True), ("n", False, False), ("", False, False), ("y", True, False)])
def test_the_command_asks_first(world, monkeypatch, capsys, answer, check, installed):
    world.releases = {NEW: [file()]}
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda question: answer)
    cli.main(["update", *(["--check"] if check else [])])
    said = capsys.readouterr().out
    assert NEW in said and __version__ in said and bool(world.ran) is installed and ("is installed" in said) is installed


def test_without_a_terminal_nothing_is_installed(world, capsys):
    world.releases = {NEW: [file()]}
    cli.main(["update"])
    assert "pip install --upgrade" in capsys.readouterr().out and world.ran == []
