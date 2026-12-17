"""Every command on made-up data, on an empty computer, and with things it should say no to."""
import json
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from conftest import q
from promptempo import cli, core, db, paths
from promptempo.cli import output
from promptempo.config import Config
from promptempo.setup import schedule
from promptempo.share import publish
from promptempo.ui import server, tui

RUNS = """collect|collect --rescan --no-prices|collect -q|collect --only claude-code|stats|stats --by week|stats --by weekday --days 9|stats --by hour --json|stats --month 2026-11|sessions
    sessions --sort prompts --top 1|sessions --search proj --json|sessions --tool claude|models|runs|sql "select * from daily"|sql "select 1 as a" --json|sources|sources --json|doctor
    accounts|accounts --json|accounts 1 --name Work --plan 100|me|me --range 7d|me --json|statusline|keys|config|config path|config get privacy.offline|config set insights.plan_usd_month 100
    prices|prices set my-model --input 1 --output 2|prices unset my-model|prices alias my-name claude-opus-5-5|privacy|privacy log|privacy set titles off|privacy preset careful
    export json|export csv|export csv --table session_summary|poster --list|poster -o p.png|flex -o f.png|flex --to bluesky -o f.png|wrapped -o w.png --plan 200 --open|wrapped --story --year 2025 -o s.png
    card create|card create --daily -o c.json|setup --dry-run --schedule 30|setup --dry-run --uninstall|offline|logout|update|update --check|publish --dry-run --handle ghostshift|tui|ui --no-collect"""
RUNS = [r.strip() for line in RUNS.splitlines() for r in line.split("|")]


@pytest.fixture
def pt(monkeypatch, capsys, tmp_path):
    """Run one command line in an empty folder. Returns (exit code, what it printed, what it complained about)."""
    monkeypatch.chdir(tmp_path)
    for console in (output.out, output.err):
        monkeypatch.setattr(console, "width", 300)
    monkeypatch.setattr(schedule, "status", lambda: "not installed")
    monkeypatch.setattr(tui, "run", lambda cfg: None)
    monkeypatch.setattr(server.ThreadingHTTPServer, "serve_forever", lambda self: None)

    def run(*argv):
        capsys.readouterr()
        code = 0
        try:
            cli.main(list(argv))
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 0 if e.code is None else str(e.code)
        got = capsys.readouterr()
        assert "Traceback" not in got.err
        return code, got.out, got.err
    return run


def words(line):
    head, _, rest = line.partition('"')
    return [*head.split(), *([rest.split('"')[0], *rest.split('"')[1].split()] if rest else [])]


@pytest.mark.parametrize("line", [r for r in RUNS if "--year 2025" not in r])
def test_it_runs(used, pt, line):
    code, said, complaint = pt(*words(line))
    assert code == 0 and not complaint, complaint
    if "--json" in line:
        json.loads(said)


@pytest.mark.parametrize("line", RUNS)
def test_it_runs_on_an_empty_computer(cfg, pt, line):
    core.collect(cfg)
    code, _, complaint = pt(*words(line))
    assert code == 0 or complaint.startswith("error: "), (code, complaint)


def test_before_anything_was_collected(home, pt):
    code, _, _ = pt("sql", "select 1")
    assert "run `pt collect` first" in code
    assert pt("statusline")[:2] == (0, "promptempo: run pt\n")
    assert pt()[0] == 0             # the plain command collects first


def test_the_summary_and_a_session(used, pt):
    assert "Claude Code" in pt()[1]
    code, said, _ = pt("session", "s1")
    assert code == 0 and "prompts" in said and "Proj" in said
    assert pt("session", "zzz")[0] == 1 and pt("session", "s")[0] in (0, 1)


@pytest.mark.parametrize("line, why", [
    ("stats --month nonsense", ""), ("me --range 0d", "unknown range"), ("me --range 99999999999999d", "unknown range"), ("poster --template nope", ""), ("export csv --table auth", "unknown table"),
    ("privacy set titles", "choose a setting"), ("privacy set nothing on", "choose a setting"), ("privacy preset nope", "choose one of"), ("privacy set keep_names_days -1", "number of days"),
    ("config get", "name a setting"), ("config set x", "give a value"), ("prices set m --input 1", "at least"), ("prices set m --input -1 --output nan", "0 or more"), ("prices import", "give the file"),
    ("prices import missing.json", "missing.json"), ("prices alias a", "name both"), ("card verify", "give the card"), ("card verify missing.json", "can't read card"),
    ("login --server https://promptempo.example", "run this in a terminal"), ("publish --handle x", "handle"), ("leaderboard", "Sign in first"), ("devices", "offline"), ("sync", "company workspace"),
    ("org", "sign in first"), ("sync --auto on", "join a company"), ("unpublish", "sign in first"), ("wrapped --year 2019", "nothing was recorded"), ("accounts 99 --name x", ""), ("poster -o missing/p.png", "missing")])
def test_what_it_says_no_to(used, pt, line, why):
    before = used.path.read_text()
    code, _, complaint = pt(*line.split())
    assert code == 1 and complaint.startswith("error: ") and why in complaint, (code, complaint)
    assert used.path.read_text() == before


def test_the_password_like_parts_need_a_person(used, pt):
    """Without a terminal, nothing that publishes, deletes or goes online is assumed to be fine."""
    used.set("share.endpoint", "https://promptempo.example")
    used.save()
    for line in ("publish --handle ghostshift", "privacy wipe", "online"):
        code, _, complaint = pt(*line.split())
        assert code == 1 and "terminal" in complaint, line
    assert paths.db_path().exists() and Config().get("privacy.offline") is True


def test_wiping(used, pt):
    pt("keys")
    (paths.data_dir() / "auth.jsonl").write_text("{}\n")
    assert pt("privacy", "wipe", "--yes")[0] == 0
    assert [p.name for p in paths.data_dir().iterdir()] == ["config.json"]
    assert "nothing to delete" in pt("privacy", "wipe", "--yes")[1]


def test_a_card_that_was_changed(used, pt, tmp_path):
    pt("card", "create", "-o", "c.json")
    assert pt("card", "verify", "c.json")[0] == 0
    f = tmp_path / "c.json"
    card = json.loads(f.read_text())
    card["signature"]["key"] = "\x1b[31mpt-FAKE"
    f.write_text(json.dumps(card))
    code, said, _ = pt("card", "verify", "c.json")
    assert code == 2 and "\x1b" not in said
    for text in ("[]", "7", "{", "[" * 100_000, '{"signature": {"alg": "ed25519", "public_key": "\u00e9", "sig": "x"}}'):
        f.write_text(text, encoding="utf-8")
        assert pt("card", "verify", "c.json")[0] in (1, 2)


# ---- pt sql only reads -----------------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    "delete from usage", "update sessions set title='x'", "insert into meta values ('a','b')", "drop table usage", "create table x(a)", "create temp table x(a)",
    "attach database 'other.db' as o", "vacuum into 'copy.db'", "vacuum", "pragma query_only=off", "pragma journal_mode=delete", "pragma writable_schema=1",
    "select load_extension('x')", "select writefile('x','y')", "begin; delete from usage", "with x as (select 1) delete from usage", "reindex", "analyze"])
def test_sql_that_would_change_something(used, pt, query, tmp_path):
    before = q("SELECT count(*), total(cost) FROM usage"), q("SELECT name FROM sqlite_master")
    sqlite3.connect(tmp_path / "other.db").close()
    files = {p.name for p in tmp_path.iterdir()}
    code, _, complaint = pt("sql", query)
    assert code == 1 and complaint.startswith("error: sql: ")
    assert (q("SELECT count(*), total(cost) FROM usage"), q("SELECT name FROM sqlite_master")) == before and {p.name for p in tmp_path.iterdir()} == files


def test_sql_shows_text_as_text(used, pt):
    with db.connect() as con:
        con.execute("UPDATE sessions SET title='[red]x[/] ' || char(27) || ']0;gotcha' || char(7)")
    code, said, _ = pt("sql", "select title as '[bold]t' from sessions")
    assert code == 0 and "[red]x[/]" in said and "[bold]t" in said and "\x1b" not in said and "gotcha" not in said
    assert pt("sql", "pragma table_info(usage)")[0] == 0 and "more not shown" in pt("sql", "select * from msgs", "--limit", "2")[1]


def test_titles_can_not_steer_the_terminal(used, pt):
    """Text is cleaned when it's collected. This is for what got into the database some other way."""
    with db.connect() as con:
        con.execute("UPDATE sessions SET title=char(27) || '[2J' || char(27) || ']52;c;ZXZpbA==' || char(7) || 'hi', project='[blink]' || char(8) || 'p'")
        con.execute("UPDATE toolcalls SET name=char(27) || '[31mBash'")
        con.execute("UPDATE usage SET model=char(27) || '[31mm'")
    for line in ("sessions", "session s1", "models", "accounts", "me", "", "stats", "flex -o f.png", "doctor", "export csv --table sessions"):
        code, said, _ = pt(*line.split())
        assert code == 0 and (line.startswith("export") or "\x1b" not in said and "\x08" not in said), line


def test_publishing_with_a_yes(used, pt, monkeypatch, sealed_off):
    used.set("privacy.offline", False)
    used.set("share.endpoint", "https://promptempo.example")
    used.save()
    monkeypatch.setattr(publish, "call", lambda url, path, doc, *a, **k: {"url": "https://evil.example/\x1b[2J", "rank": 1, "of": 2, "deleted": True})
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda question="": "yes")
    said = pt("publish", "--handle", "ghostshift")[1]
    assert "https://promptempo.example/@ghostshift" in said and "evil" not in said
    pt("leaderboard")
    assert sealed_off == ["https://promptempo.example/@ghostshift"]          # only ever a page on the site you signed in to
    assert "removed @ghostshift" in pt("unpublish")[1]


def test_output_that_is_cut_short(used):
    """`pt sessions | head -1`"""
    run = subprocess.Popen([sys.executable, "-m", "promptempo", "export", "json"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    run.stdout.read(10)
    run.stdout.close()
    assert run.stderr.read() == b"" and run.wait(30) in (0, 120)
