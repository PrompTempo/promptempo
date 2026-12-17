"""Collecting: an empty computer, several collections at once, and sign-ins."""
import multiprocessing
import os
import time

import pytest

from conftest import claude_rows, iso, jsonl, q
from promptempo import core, db, paths
from promptempo.cloud import client
from promptempo.collect import auth, util
from promptempo.collect.adapters.codex import Codex
from promptempo.config import Config


def test_a_computer_without_any_tools(home, cfg):
    r = core.collect(cfg)
    assert r["error"] is None and r["new_usage"] == 0
    p = core.payload(cfg)
    assert p["sessions"] == [] and p["facts"] == [] and p["insights"]["all"]["persona"] is None
    assert not any(d.found for d in core.detect(cfg))


def _collect(home, pt, at):
    os.environ["PROMPTEMPO_HOME"] = str(pt)
    paths.HOME = util.HOME = home
    time.sleep(max(0, at - time.time()))
    core.collect(Config())


def test_several_collections_at_once(home):
    """The schedule, the dashboard and the terminal can all collect in the same moment."""
    for i in range(30):
        rows = [{**r, "uuid": f"{i}{r.get('uuid')}", "requestId": f"r{i}", **({"message": {**r["message"], "id": f"m{i}"}} if "message" in r else {})} for r in claude_rows(f"s{i}")]
        jsonl(home / f".claude/projects/p/s{i}.jsonl", rows)
    many = [multiprocessing.get_context("spawn").Process(target=_collect, args=(home, paths.data_dir(), time.time() + 3)) for _ in range(4)]
    for p in many:
        p.start()
    for p in many:
        p.join(60)
    assert [p.exitcode for p in many] == [0] * 4
    assert q("SELECT count(*), sum(out) FROM usage") == [(30, 30 * 200)]
    assert q("SELECT count(*) FROM sessions WHERE title='Fixing the bug'") == [(30,)]
    assert q("PRAGMA integrity_check") == [("ok",)]


def test_a_source_that_fails_does_not_stop_the_others(home, cfg, monkeypatch):
    monkeypatch.setattr(Codex, "collect", lambda self, c: 1 / 0)
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    r = core.collect(cfg)
    assert r["new_usage"] == 1 and "codex: ZeroDivisionError" in r["error"]


def test_a_tool_turned_off(home, cfg):
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    cfg.set("sources.disabled", ["claude-code"])
    core.collect(cfg)
    assert q("SELECT count(*) FROM usage") == [(0,)]


# ---- which account --------------------------------------------------------------------------

def test_a_second_settings_folder_tells_accounts_apart(home, cfg):
    """Without the hook, for somebody who keeps one folder per account."""
    jsonl(home / ".claude-work/projects/p/s1.jsonl", claude_rows("s1"))
    jsonl(home / ".claude-play/projects/p/s2.jsonl", [{**r, "uuid": f"2{r.get('uuid')}"} for r in claude_rows("s2")])
    (home / ".claude-work/.claude.json").write_text('{"oauthAccount": {"accountUuid": "1a2b3c4d-1111", "emailAddress": "me@mail.example"}}')
    core.collect(cfg)
    who = auth.short_hash("1a2b3c4d-1111")
    assert q("SELECT sid, fp, account, how FROM auth ORDER BY sid") == [("s1", f"acct:{who}", who, "folder"), ("s2", "dir:claude-play", None, "folder")]


def test_every_row_counts_whatever_wrote_it(home, cfg):
    """Nothing depends on which collection a row came from."""
    con = db.connect()
    con.execute("INSERT INTO usage(h, tool, sid, device, ts, model, inp, out, cread, cw5, cw1, first_run, last_run) VALUES (1,'claude-code','old','box',?,'claude-opus-5-5',1000000,0,0,0,0,0,0)", (time.time() - 86400,))
    con.execute("INSERT INTO sessions(tool, sid, device, title, meta, first_run) VALUES ('claude-code','old','box','Old','{\"from\": \"elsewhere\"}',0)")
    con.commit()
    core.collect(cfg)
    assert core.payload(cfg)["sessions"][0]["cost"] == 4
    cfg.set("accounts", {"none:claude-code": {"sync": True}})
    rows, _ = client.build_days(con, cfg, {"policy": {"keep_days": 30, "detail": "tools"}})
    con.close()
    assert [(r["model"], r["cost"], r["responses"]) for r in rows] == [("claude-opus-5-5", 4, 1)]


def test_the_sign_in_log_can_hold_nonsense(home, cfg):
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    jsonl(paths.auth_log(), [{"sid": "s1", "fp": "key:abc", "src": "API key", "ts": 1794000000}, {"sid": ["x"], "fp": {}}, 7, {"sid": "s1", "fp": "\x1b[31m", "ts": "now"}])
    core.collect(cfg)
    assert ("s1", "API key", "key:abc") in q("SELECT sid, src, fp FROM auth")
    assert not q("SELECT 1 FROM auth WHERE instr(fp, char(27))")


def test_old_names_are_forgotten(home, cfg):
    jsonl(home / ".claude/projects/p/s1.jsonl", [{**r, "timestamp": "2026-01-10T12:00:00Z"} if "timestamp" in r else r for r in claude_rows()])
    jsonl(home / ".claude/projects/p/s2.jsonl", [{"type": "user", "uuid": "n", "sessionId": "s2", "timestamp": iso(time.time()), "message": {"role": "user", "content": "today"}}])
    cfg.set("privacy.keep_names_days", 30)
    core.collect(cfg)
    assert dict(q("SELECT sid, title FROM sessions")) == {"s1": None, "s2": "today"} and q("SELECT count(*) FROM usage") == [(1,)]


def test_a_home_folder_with_brackets(home, cfg, monkeypatch):
    odd = home / "me [work]"
    monkeypatch.setattr(paths, "HOME", odd)
    jsonl(odd / ".claude/projects/p/s1.jsonl", claude_rows())
    core.collect(cfg)
    assert q("SELECT count(*) FROM usage") == [(1,)]
    assert any(d.found for d in core.detect(cfg))


@pytest.mark.parametrize("text", ["2026-11-10T12:00:00Z", "2026-11-10T12:00:00.5Z", "2026-11-10T12:00:00.25+00:00", "2026-11-10 12:00:00.1234567Z", "2026-11-10T12:00:00.12345"])
def test_times_with_any_fraction(text):
    assert 0 <= util.iso_ts(text) - 1794312000 < 1


def test_a_neighbours_home_folder_is_not_yours(home):
    assert util.clean_project(str(home) + "ville/secret/App") == "App"
    assert util.clean_project(str(home / "secret/App")) == os.path.join("secret", "App")
