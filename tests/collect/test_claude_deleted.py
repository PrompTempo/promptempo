"""Claude Code sessions whose logs are gone: what's counted from its other files, what's estimated, and what never is."""
import datetime as dt
import json
import os

import pytest

from conftest import jsonl, q
from promptempo import accounts, core, db
from promptempo.share import profile

FIRST = dt.datetime(2026, 10, 17, 12)           # the oldest log still there
OPUS = "claude-opus-5-5"


def iso(t):
    return t.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def reply(sid, mid, at, model=OPUS, out=1000, **more):
    return {"type": "assistant", "uuid": f"{sid}-{mid}", "sessionId": sid, "timestamp": iso(at),
            "message": {"id": mid, "model": model, "usage": {"input_tokens": 0, "output_tokens": out, "cache_read_input_tokens": 9000}}, **more}


def total(sid, began, **models):
    return {"type": "cost-state", "sessionId": sid, "startTime": int(began.timestamp() * 1000), "modelUsage": models}


def log(home, sid, rows, at, folder=""):
    f = home / ".claude/projects/app" / folder / f"{sid}.jsonl"
    jsonl(f, rows)
    os.utime(f, (at.timestamp(), at.timestamp()))
    return f


def day(n):
    return (FIRST + dt.timedelta(days=n)).date().isoformat()


def logged(home, days):
    """One reply of 10,000 tokens a day."""
    for n in range(days):
        at = FIRST + dt.timedelta(days=n)
        log(home, f"s{n}", [reply(f"s{n}", f"m{n}", at)], at)


def stats(home, days, tokens, before):
    (home / ".claude/stats-cache.json").write_text(json.dumps({
        "lastComputedDate": day(days - 1), "modelUsage": {OPUS: {"inputTokens": 0, "outputTokens": 100, "cacheReadInputTokens": 900}},
        "dailyModelTokens": [{"date": day(n), "tokensByModel": {OPUS: v}} for n, v in [*((n, tokens) for n in range(days)), *before.items()]]}))


@pytest.fixture
def months(home):
    """20 days with logs, which stats-cache.json has at twice their size, and two days before them without."""
    logged(home, 20)
    stats(home, 20, 20000, {-9: 60000, -8: 20000})
    return home


def test_nothing_is_estimated_unasked(months, cfg):
    core.collect(cfg)
    assert q("SELECT count(*), sum(out) FROM usage") == [(20, 20000)]


def test_estimate(months, cfg):
    cfg.set("sources.estimate_deleted", True)
    for _ in range(2):
        core.collect(cfg)
        assert q("SELECT sid, out, cread FROM usage WHERE sid LIKE 'estimate-%' ORDER BY sid") == [
            ("estimate-2026-10-08", 3000, 27000), ("estimate-2026-10-09", 1000, 9000)]        # half, for what's logged twice
    cfg.set("sources.estimate_deleted", False)
    core.collect(cfg)
    assert q("SELECT count(*) FROM usage") == [(20,)] and q("SELECT count(*) FROM sessions WHERE sid LIKE 'estimate-%'") == [(0,)]


def test_estimate_leaves_out_what_is_counted(months, cfg):
    core.collect(cfg)
    con = db.connect()
    con.execute("INSERT INTO usage(h, tool, sid, ts, model, inp, out, cread, cw5, cw1) VALUES (1, 'claude-code', 'old', ?, ?, 0, 1000, 9000, 0, 0)",
                ((FIRST - dt.timedelta(days=9)).timestamp(), OPUS))
    con.commit()
    con.close()
    cfg.set("sources.estimate_deleted", True)
    core.collect(cfg)
    assert q("SELECT sum(inp+out+cread) FROM usage WHERE sid LIKE 'estimate-%'")[0][0] == pytest.approx(30000, abs=5)


@pytest.mark.parametrize("tokens, days", [(100000, 20), (5000, 20), (20000, 5)])
def test_no_estimate_without_a_good_comparison(home, cfg, tokens, days):
    """Too far off either way, or too few days in both."""
    logged(home, days)
    stats(home, days, tokens, {-3: 20000})
    cfg.set("sources.estimate_deleted", True)
    core.collect(cfg)
    assert q("SELECT count(*) FROM usage") == [(days,)]


def test_an_estimate_never_leaves(months, cfg):
    core.collect(cfg)
    con = db.connect()
    before = profile.body(con, cfg, "someone")
    cfg.set("sources.estimate_deleted", True)
    cfg.set("accounts", {"none:claude-code": {"sync": True}})
    core.collect(cfg)
    after = profile.body(con, cfg, "someone")
    assert {k: v for k, v in after.items() if k != "issued"} == {k: v for k, v in before.items() if k != "issued"}
    assert con.execute("SELECT count(*) FROM usage").fetchone() == (22,)
    for purpose in ("share", "sync"):
        assert accounts.scoped(con, cfg, purpose).execute("SELECT count(*) FROM usage").fetchone() == (20,)
    con.close()


def test_prompts_and_last_session_without_a_log(home, cfg):
    log(home, "s1", [{"type": "user", "uuid": "u1", "sessionId": "s1", "timestamp": iso(FIRST), "message": {"content": "logged"}}, reply("s1", "m1", FIRST)], FIRST)
    said = lambda sid, text, at: {"display": text, "timestamp": int(at.timestamp() * 1000), "project": str(home / "old"), "sessionId": sid}
    old = FIRST - dt.timedelta(days=100)
    jsonl(home / ".claude/history.jsonl", [said("gone", "fix it", old), said("gone", "/compact", old), said("gone", "!ls", old),
                                           said("gone", "and test it", old + dt.timedelta(minutes=5)), said("s1", "logged", FIRST),
                                           said("new", "log not written yet", FIRST + dt.timedelta(days=1))])
    use = {"claude-haiku-5-5[1m]": {"inputTokens": 1000000, "outputTokens": 10, "cacheReadInputTokens": 20, "cacheCreationInputTokens": 30}}
    (home / ".claude.json").write_text(json.dumps({"projects": {name: {"lastSessionId": sid, "lastModelUsage": use}
                                                                for name, sid in (("old", "gone"), ("app", "s1"), ("x", "unknown"))}}))
    for _ in range(2):
        core.collect(cfg)
        assert q("SELECT sid, chars FROM msgs WHERE role='user' ORDER BY ts") == [("gone", 6), ("gone", 11), ("s1", 6)]
        assert q("SELECT model, inp, out, cread, cw5 FROM usage WHERE sid='gone'") == [("claude-haiku-5-5", 1000000, 10, 20, 30)]
    assert q("SELECT count(*) FROM usage") == [(2,)]
    assert q("SELECT c_in FROM usage WHERE sid='gone'")[0][0] == pytest.approx(0.1)          # many requests, so not the price of one long one
    assert q("SELECT title, project FROM sessions WHERE sid='gone'") == [("fix it", "old")]


def test_a_total_that_began_in_a_deleted_log_is_not_counted_again(home, cfg):
    """A session goes on from one whose log is gone. What that one used is in the total, and may be counted already."""
    log(home, "s1", [reply("s1", "m1", FIRST), total("s1", FIRST - dt.timedelta(days=16), **{OPUS: {"outputTokens": 999000}})], FIRST)
    core.collect(cfg)
    assert q("SELECT count(*), sum(out) FROM usage") == [(1, 1000)]


def test_a_deleted_subagent_log_is_not_counted_again(home, cfg):
    log(home, "s1", [reply("s1", "m1", FIRST)], FIRST)
    agent = log(home, "agent-a", [reply("s1", "m2", FIRST, isSidechain=True)], FIRST, "s1/subagents")
    core.collect(cfg)
    agent.unlink()
    log(home, "s1", [total("s1", FIRST - dt.timedelta(seconds=5), **{OPUS: {"outputTokens": 2000, "cacheReadInputTokens": 18000}})], FIRST)
    core.collect(cfg)
    assert q("SELECT count(*), sum(out) FROM usage") == [(2, 2000)]
