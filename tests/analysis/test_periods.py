"""period() takes shortcuts to be fast. It has to give exactly what plain, slow queries give."""
import collections
import datetime as dt
import time

import pytest

from conftest import fill
from promptempo import db
from promptempo.analysis import insights, summary
from promptempo.analysis.periods import FIRST_DAY, LOCAL_DAY, local_seconds, period, resolve_range, streak_runs
from promptempo.text import model_label


def plainly(con, start, end, tools=None):
    """The same numbers worked out the obvious way: SQLite turns every timestamp into a local date."""
    w, a = f"{LOCAL_DAY} BETWEEN ? AND ?", [start, end]
    if tools:
        w, a = w + f" AND tool IN ({','.join('?' * len(tools))})", a + tools
    q = lambda sql, n=1: con.execute(sql, a * n).fetchall()
    cost, n, *tokens = q(f"SELECT coalesce(sum(cost),0), count(*), coalesce(sum(inp),0), coalesce(sum(out),0), coalesce(sum(cread),0), coalesce(sum(cw5+cw1),0) FROM usage WHERE {w}")[0]
    prompts, replies, chars = q(f"SELECT coalesce(sum(role='user'),0), coalesce(sum(role='assistant'),0), coalesce(sum(CASE WHEN role='user' THEN chars END),0) FROM msgs WHERE {w}")[0]
    days = collections.defaultdict(lambda: [0.0, 0, 0])
    for d, c, k in q(f"SELECT {LOCAL_DAY}, sum(cost), count(*) FROM usage WHERE {w} GROUP BY 1"):
        days[d][:2] = round(c, 4), k
    for d, p in q(f"SELECT {LOCAL_DAY}, sum(role='user') FROM msgs WHERE {w} GROUP BY 1"):
        days[d][2] = p
    hours = [0] * 24
    for h, p in q(f"SELECT cast(strftime('%H', ts,'unixepoch','localtime') as int), count(*) FROM msgs WHERE {w} AND role='user' GROUP BY 1"):
        hours[h] = p
    models = collections.Counter()
    for m, k in q(f"SELECT model, count(*) FROM usage WHERE {w} GROUP BY 1"):
        models[model_label(m)] += k
    return {"cost": round(cost, 2), "responses": n, "tokens": dict(zip(("input", "output", "cache_read", "cache_write"), tokens)), "prompts": prompts, "replies": replies, "prompt_chars": chars,
            "daily": [[d, *days[d]] for d in sorted(days)], "prompts_by_hour": hours, "models": dict(models), "tool_calls": q(f"SELECT count(*) FROM toolcalls WHERE {w}")[0][0],
            "sessions": q(f"SELECT count(*) FROM (SELECT tool, sid FROM usage WHERE {w} UNION SELECT tool, sid FROM msgs WHERE {w})", 2)[0][0],
            "tools": {t: (round(c, 2), k) for t, c, k in q(f"SELECT tool, sum(cost), count(*) FROM usage WHERE {w} GROUP BY 1")}}


@pytest.mark.parametrize("zone", ["UTC", "America/Toronto", "Australia/Lord_Howe", "Asia/Kolkata"])
def test_the_same_numbers_as_plain_queries(home, monkeypatch, zone):
    """In places whose clocks change by an hour, by half an hour, and not at all."""
    if not hasattr(time, "tzset"):
        pytest.skip("this system can't change its time zone for one program")
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        con = db.connect()
        fill(con, usage=6000, recent=2000, sessions=80)
        today = dt.date.today()
        back = lambda n: (today - dt.timedelta(days=n)).isoformat()
        for start, end, tools in ((FIRST_DAY, back(0), None), (back(0), back(0), None), (back(6), back(0), None), (back(29), back(0), ["codex"]), (back(300), back(100), None),
                                  (back(90), back(60), ["claude-code", "gemini-cli"]), ("2019-01-01", "2019-12-31", None)):
            got, want = period(con, start, end, tools), plainly(con, start, end, tools)
            same = {**{k: got[k] for k in want}, "models": {m["name"]: m["responses"] for m in got["models"]},
                    "tools": {t["id"]: (t["cost"], t["responses"]) for t in got["tools"] if t["responses"]}}
            assert same == want, (zone, start, end)
            assert got["active_days"] == len(want["daily"]) and sum(t.get("prompts", 0) for t in got["tools"]) == got["prompts"]
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_short_range_is_quick_in_a_large_database(home, cfg):
    con = db.connect()
    fill(con, usage=66_000, recent=65_000)
    today = dt.date.today().isoformat()
    start = time.perf_counter()
    for _ in range(5):
        period(con, today, today)
    one_day = time.perf_counter() - start
    start = time.perf_counter()
    period(con, FIRST_DAY, today)
    summary.totals(con, FIRST_DAY, today)
    everything = time.perf_counter() - start
    insights.cached(con, cfg)
    start = time.perf_counter()
    insights.cached(con, cfg)
    again = time.perf_counter() - start
    print(f"five single days {one_day:.2f} s, all time {everything:.2f} s, insights a second time {again:.3f} s")
    assert one_day < 1 and everything < 3 and again < 0.5


def test_local_seconds_is_the_local_clock(home):
    con, now = db.connect(), int(time.time())
    sql = local_seconds(now - 500 * 86400, now)
    for ts in range(now - 500 * 86400, now, 86400 * 3 + 12345):
        mine, theirs = con.execute(f"SELECT CAST({sql}/3600 AS INT)%24, CAST(strftime('%H', ts,'unixepoch','localtime') AS INT) FROM (SELECT {ts} AS ts)").fetchone()
        assert mine == theirs


def test_ranges():
    day = dt.date(2026, 12, 17)
    assert resolve_range("7d", today=day)[:2] == ("2026-12-11", "2026-12-17") and resolve_range("2026-02", today=day)[:2] == ("2026-02-01", "2026-02-28")
    assert resolve_range("2026", today=day)[:2] == ("2026-01-01", "2026-12-17") and resolve_range("2026-12", today=day)[1] == "2026-12-31"
    for bad in ("0d", "-1d", "100000d", "2026-13", "soon"):
        with pytest.raises(ValueError):
            resolve_range(bad, today=day)
    assert [n for _, n in streak_runs(["2026-03-01", "2026-02-28", "2026-03-03", "2026-02-28"])] == [1, 2, 1]
