"""The optional Claude Code hook: what `pt setup` does to Claude Code's settings, and that every statement at the top of
hooks/claude_session_start.py is true."""
import ast
import io
import json
import os
import re
import shlex
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from conftest import claude_rows, jsonl, q
from promptempo import core, paths, privacy
from promptempo.cli import main
from promptempo.config import Config
from promptempo.hooks import claude_session_start as it
from promptempo.setup import hook
from promptempo.ui import export

SECRET = "sk-ant-not-a-real-key"
WHO = "1a2b3c4d-0000-4000-8000-000000000000"
EVENT = json.dumps({"session_id": "s1", "source": "startup", "cwd": "caf\u00e9/private-project", "transcript_path": "secret.jsonl"}, ensure_ascii=False).encode()

# runs the hook and reports every file it opens, every program it starts and every connection it makes
WATCH = """
import json, runpy, sys
seen, out, code = [], open(sys.argv[1], "w"), None
def watch(event, args):
    if event == "open" and not isinstance(args[0], int):
        mode, flags = args[1], args[2]
        seen.append(["open", str(args[0]), any(c in mode for c in "wax+") if mode else bool((flags or 0) & 3)])
    elif event.startswith(("socket.", "subprocess.", "os.exec", "os.posix_spawn", "os.spawn", "os.system", "os.fork", "os.startfile", "os.remove", "os.rename", "urllib.", "http.")):
        seen.append([event, "", True])
sys.addaudithook(watch)
try:
    runpy.run_path(sys.argv[2], run_name="__main__")
except SystemExit as e:
    code = e.code
json.dump([code, seen], out)
"""


@pytest.fixture
def start(home):
    """Start the hook the way Claude Code does. Returns what it wrote."""
    def run(event=EVENT, argv=None, cwd=None, **env):
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), **env}
        r = subprocess.run(argv or [sys.executable, str(hook.SCRIPT)], input=event, capture_output=True, env=env, cwd=cwd)
        assert (r.returncode, r.stdout, r.stderr) == (0, b"", b"")             # never an error, never a word
        return [json.loads(line) for line in paths.auth_log().read_text().splitlines()] if paths.auth_log().exists() else []
    return run


def sign_in(folder, who=WHO):
    folder.mkdir(exist_ok=True)
    (folder / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": who, "emailAddress": "me@mail.example", "displayName": "Sam"}, "projects": {"private": {}}}))


# ---- what it reads and writes ----------------------------------------------------------------

def test_the_line_it_writes(start):
    line, = start(ANTHROPIC_API_KEY=SECRET)
    assert line == {"tool": "claude-code", "sid": "s1", "ts": line["ts"], "src": "API key", "fp": "key:" + it.short_hash(SECRET), "account": None, "how": "hook"}
    assert abs(time.time() - line["ts"]) < 60 and re.fullmatch(r"key:[0-9a-f]{12}", line["fp"])
    example = json.loads(re.search(r"\{\"tool\".*?\}", it.__doc__, re.S)[0])
    assert list(example) == list(line) and example["src"] == "API key" and re.fullmatch(r"key:[0-9a-f]{12}", example["fp"])
    if sys.platform != "win32":
        assert paths.auth_log().stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("env, kind, short, hashed", [
    ({"CLAUDE_CODE_USE_BEDROCK": "1", "AWS_PROFILE": "larkfield", "ANTHROPIC_API_KEY": SECRET}, "Amazon Bedrock", "aws", "larkfield"),
    ({"CLAUDE_CODE_USE_VERTEX": "1", "ANTHROPIC_VERTEX_PROJECT_ID": "larkfield"}, "Google Vertex", "gcp", "larkfield"),
    ({"ANTHROPIC_AUTH_TOKEN": SECRET, "ANTHROPIC_API_KEY": "x"}, "ANTHROPIC_AUTH_TOKEN", "bearer", SECRET), ({"ANTHROPIC_API_KEY": SECRET, "CLAUDE_CODE_OAUTH_TOKEN": "x"}, "API key", "key", SECRET),
    ({"CLAUDE_CODE_OAUTH_TOKEN": SECRET}, "Long-lived token", "tok", SECRET), ({}, "claude.ai login", "acct", WHO)])
def test_each_way_to_sign_in_is_kept_as_a_hash(home, env, kind, short, hashed):
    sign_in(home)
    assert it.credential(env) == (kind, f"{short}:{it.short_hash(hashed)}", None if env else it.short_hash(WHO))
    assert re.fullmatch("[0-9a-f]{12}", it.short_hash(hashed))


def test_an_account_in_another_folder_or_none_at_all(home):
    assert it.credential({}) is None                        # nobody signed in: nothing to note
    sign_in(home / "second", "99999999-x")
    assert it.credential({"CLAUDE_CONFIG_DIR": str(home / "second")})[1] == "acct:" + it.short_hash("99999999-x")
    for odd in ('{"oauthAccount": ["broken"]}', "[]", "{", '{"oauthAccount": {"accountUuid": 7}}', "[" * 100_000):
        (home / ".claude.json").write_text(odd)
        assert it.credential({}) is None


def test_it_reads_only_the_variables_it_names(home):
    """Asked for in the code, written in the text at the top: the same list."""
    class Env(dict):
        asked = set()

        def get(self, name, default=None):
            self.asked.add(name)
            return super().get(name, default)
    for env in ({}, {"CLAUDE_CODE_USE_BEDROCK": "1"}, {"CLAUDE_CODE_USE_VERTEX": "1"}):
        it.credential(Env(env))
    named = set(re.findall(r"\b[A-Z]+(?:_[A-Z]+)+\b", it.__doc__.split("What it writes")[0]))
    assert Env.asked == named and len(named) == 8


def test_it_opens_nothing_else_and_starts_nothing(start, home, tmp_path):
    """Watched by Python itself: every file, program and connection."""
    sign_in(home)
    for decoy in (".claude/projects/p/s1.jsonl", ".claude/settings.json", ".claude/.credentials.json", ".claude/sessions/1.json", "secret.jsonl"):
        jsonl(home / decoy, [{}])
    paths.config_path().write_text("{}")
    start(argv=[sys.executable, "-c", WATCH, str(tmp_path / "seen.json"), str(hook.SCRIPT)])
    code, seen = json.loads((tmp_path / "seen.json").read_text())
    assert code == 0 and {what for what, _, _ in seen} == {"open"}
    inside = {(os.path.relpath(p, tmp_path).replace(os.sep, "/"), wrote) for _, p, wrote in seen if p.startswith(str(tmp_path))}
    assert inside - {("pt/managed.json", False)} == {("home/.claude.json", False), ("pt/config.json", False), ("pt/auth.jsonl", True)}
    assert [p for _, p, wrote in seen if wrote and not p.endswith("auth.jsonl") and ".pyc" not in p] == []
    assert "me@mail.example" not in paths.auth_log().read_text() and WHO not in paths.auth_log().read_text()


def test_it_has_no_way_to_do_more():
    with open(it.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names == {"hashlib", "json", "os", "sys", "time", "pathlib", "promptempo", "promptempo.config"}
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "os"}
    assert used == {"environ"} and not any(isinstance(n, ast.Name) and n.id in ("print", "open", "exec", "eval") for n in ast.walk(tree))


@pytest.mark.parametrize("event", [b"", b"{", b"[]", b"7", b'{"session_id": null}', b'{"session_id": {"a": 1}}', b"\xff\xfe", b"[" * 100_000])
def test_nonsense_is_passed_over(start, event):
    assert start(event, ANTHROPIC_API_KEY=SECRET) == []


def test_settings_that_can_not_be_read(start):
    paths.config_path().write_text("{")             # the app itself would stop here and say so
    assert start(ANTHROPIC_API_KEY=SECRET) == []


def test_a_data_folder_that_can_not_be_written(start, home):
    blocked = home / "a-file"
    blocked.write_text("")
    start(ANTHROPIC_API_KEY=SECRET, PROMPTEMPO_HOME=str(blocked))
    assert blocked.read_text() == "" and not paths.auth_log().exists()


@pytest.mark.parametrize("system, folder", [("Linux", ".local/share/promptempo"), ("Darwin", "Library/Application Support/promptempo"), ("Windows", "AppData/Local/promptempo")])
def test_the_same_on_every_system(home, monkeypatch, system, folder):
    sign_in(home)
    monkeypatch.setattr(paths, "SYSTEM", system)
    for v in ("PROMPTEMPO_HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.delenv(v)
    monkeypatch.setattr("promptempo.managed.load", dict)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(EVENT)))
    it.main()
    line = json.loads((home / folder / "auth.jsonl").read_text())
    assert (line["sid"], line["src"], line["fp"], line["account"]) == ("s1", "claude.ai login", "acct:" + it.short_hash(WHO), it.short_hash(WHO))


# ---- privacy: what's sent is looked at in tests/cloud/test_what_leaves.py ----------------------------

def test_turned_off_it_writes_nothing_and_forgets(start, home, cfg):
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    start(ANTHROPIC_API_KEY=SECRET)
    core.collect(cfg)
    assert q("SELECT sid, fp, how FROM auth") == [("s1", "key:" + it.short_hash(SECRET), "hook")]
    main(["privacy", "set", "auth_fingerprints", "off"])
    assert q("SELECT * FROM auth") == [] and not paths.auth_log().exists()
    assert start(ANTHROPIC_API_KEY=SECRET) == []
    main(["privacy", "set", "auth_fingerprints", "on"])
    start(ANTHROPIC_API_KEY="another")
    core.collect(Config())
    assert q("SELECT sid, fp FROM auth") == [("s1", "key:" + it.short_hash("another"))]


def test_a_file_you_make_holds_it(start, home, cfg):
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    start(ANTHROPIC_API_KEY=SECRET)
    core.collect(cfg)
    fp = "key:" + it.short_hash(SECRET)
    cfg.set("accounts", {fp: {"name": "Day job"}})
    made = export.html(core.payload(cfg))
    assert fp in made and "Day job" in made and SECRET not in made


def test_the_app_works_without_it(home, cfg):
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    core.collect(cfg)
    s, = core.payload(cfg)["sessions"]
    assert s["auth"] == "Not recorded" and s["cost"] > 0


def test_turning_it_off_is_one_of_the_privacy_settings():
    assert privacy.key_of("auth_fingerprints") == "store_auth_fingerprints"


# ---- pt setup ------------------------------------------------------------------------------------

@pytest.fixture
def settings(home):
    f = home / ".claude/settings.json"
    f.parent.mkdir()
    f.write_text('{"model": "opus"}')
    return f


def answer(monkeypatch, text):
    asked = []
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: text is not None))
    monkeypatch.setattr("builtins.input", lambda question: asked.append(question) or text)
    return asked


def test_setup_shows_the_hook_and_asks(settings, monkeypatch, capsys):
    asked = answer(monkeypatch, "")
    main(["setup"])
    said = re.sub(r"\s+", "", capsys.readouterr().out)
    assert len(asked) == 1 and re.sub(r"\s+", "", str(settings)) in said and re.sub(r"\s+", "", hook.command()) in said and "optional" in said
    assert settings.read_text() == '{"model": "opus"}' and list(settings.parent.iterdir()) == [settings]
    answer(monkeypatch, "y")
    main(["setup"])
    assert hook.installed()
    asked = answer(monkeypatch, "y")
    before = settings.read_text()
    main(["setup"])                             # it's there: nothing to ask, nothing to write
    assert asked == [] and settings.read_text() == before
    main(["setup", "--uninstall"])
    assert json.loads(settings.read_text()) == {"model": "opus"}


def test_setup_without_a_terminal_needs_a_flag(settings, monkeypatch, capsys):
    answer(monkeypatch, None)
    with pytest.raises(SystemExit) as no:
        main(["setup"])
    assert no.value.code not in (0, None) and "--yes" in str(no.value.code) + "".join(capsys.readouterr()) and not hook.installed()
    main(["setup", "--no-hook"])
    main(["setup", "--dry-run"])
    assert settings.read_text() == '{"model": "opus"}'
    main(["setup", "--yes"])
    assert hook.installed()


def test_an_odd_pace_stops_before_anything_changes(settings, monkeypatch):
    answer(monkeypatch, "y")
    with pytest.raises((SystemExit, ValueError)):
        main(["setup", "--schedule", "99999", "--yes"])
    assert not hook.installed()


def test_the_hook_goes_in_and_out_without_a_trace(home):
    f = home / ".claude/settings.json"
    f.parent.mkdir()
    mine = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "bell"}]}],
                                       "SessionStart": [{"matcher": "startup", "hooks": [{"type": "command", "command": "mine"}]}]}, "note": "caf\u00e9"}
    f.write_text(json.dumps(mine), encoding="utf-8")
    f.chmod(0o600)
    assert hook.install(uninstall=True) == [] and not hook.installed()
    hook.install()
    hook.install()                  # twice is once
    now = json.loads(f.read_text(encoding="utf-8"))
    assert hook.up_to_date() and len(now["hooks"]["SessionStart"]) == 2 and now["hooks"]["Stop"] == mine["hooks"]["Stop"]
    assert now["hooks"]["SessionStart"][-1]["hooks"] == [{"type": "command", "command": hook.command(), "timeout": 5}]
    assert f.stat().st_mode & 0o777 == 0o600 or sys.platform == "win32"
    assert any(p.name.startswith("settings.json.promptempo-backup-") for p in f.parent.iterdir())
    hook.install(uninstall=True)
    assert json.loads(f.read_text(encoding="utf-8")) == mine


@pytest.mark.skipif(sys.platform == "win32", reason="links need special rights")
def test_settings_kept_in_a_dotfiles_folder(home):
    real = home / "dotfiles/claude.json"
    real.parent.mkdir()
    real.write_text("{}")
    (home / ".claude").mkdir()
    (home / ".claude/settings.json").symlink_to(real)
    hook.install()
    assert (home / ".claude/settings.json").is_symlink() and "SessionStart" in real.read_text()


@pytest.mark.parametrize("text", ["{", "[]", '{"hooks": []}', '{"hooks": {"SessionStart": "x"}}', '{"hooks": {"SessionStart": [{"hooks": ["x"]}]}}', "[" * 100_000])
def test_odd_settings_are_left_alone(home, text):
    f = home / ".claude/settings.json"
    f.parent.mkdir()
    f.write_text(text)
    with pytest.raises(ValueError, match="left alone"):
        hook.install()
    assert f.read_text() == text and not hook.installed()


@pytest.mark.parametrize("system, python, written", [
    ("Linux", "/home/me/my env/python", "'/home/me/my env/python' "), ("Darwin", "/home/me/env/python", "/home/me/env/python "),
    ("Windows", r"C:\Users\me\env\python.exe", "C:/Users/me/env/python.exe "), ("Windows", r"C:\My Files\python.exe", '"C:/My Files/python.exe" ')])
def test_the_command_survives_the_shell(home, monkeypatch, system, python, written):
    monkeypatch.setattr(paths, "SYSTEM", system)
    monkeypatch.setattr(sys, "executable", python)
    monkeypatch.setattr(hook, "SCRIPT", "/lib/" + hook.FILE)
    assert hook.command() == written + "/lib/" + hook.FILE and hook._ours({"command": hook.command()})
    assert shlex.split(hook.command())[0] == python.replace("\\", "/")


def test_the_command_really_starts_the_hook(start):
    line, = start(argv=shlex.split(hook.command()), ANTHROPIC_API_KEY=SECRET)
    assert line["sid"] == "s1"


def test_a_project_can_not_bring_its_own_code(start, tmp_path):
    """Claude Code starts the hook in the project's folder, and that can be a repository from anybody."""
    project = tmp_path / "project"
    for name in ("json.py", "platform.py", "hashlib.py", "promptempo/__init__.py", "promptempo/paths.py"):
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(f"open({str(tmp_path / 'ran')!r}, 'w')")
    line, = start(argv=shlex.split(hook.command()), cwd=project, ANTHROPIC_API_KEY=SECRET)
    assert line["sid"] == "s1" and not (tmp_path / "ran").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has other ways to find the home folder")
def test_without_a_home_folder(start, tmp_path):
    code = "import os, runpy, sys; os.path.expanduser = lambda p: p; runpy.run_path(sys.argv[1], run_name='__main__')"
    start(argv=[sys.executable, "-c", code, str(hook.SCRIPT)])              # an exit code or a word would fail in there
    r = subprocess.run([sys.executable, "-c", "import os; os.path.expanduser = lambda p: p; import promptempo.paths"], capture_output=True, text=True)
    assert r.returncode == 1 and "home folder" in r.stderr and "Traceback" not in r.stderr


def test_settings_stay_private_also_if_writing_fails(home, monkeypatch):
    f = home / ".claude/settings.json"
    f.parent.mkdir()
    f.write_text('{"hooks": {"SessionStart": [{"matcher": "startup", "hooks": []}]}}')
    f.chmod(0o600)
    modes, real = [], hook.shutil.copymode

    def copymode(a, b):
        modes.append(os.stat(b).st_mode & 0o777)
        real(a, b)
    monkeypatch.setattr(hook.shutil, "copymode", copymode)
    hook.install()
    assert json.loads(f.read_text())["hooks"]["SessionStart"][0] == {"matcher": "startup", "hooks": []}        # an empty one of somebody else's stays
    assert modes == [0o600] or sys.platform == "win32"

    def full(*a):
        raise OSError("no space left")
    before = f.read_text()
    monkeypatch.setattr(hook.shutil, "copymode", full)
    with pytest.raises(OSError):
        hook.install()
    assert f.read_text() == before and not list(f.parent.glob(".settings*"))
