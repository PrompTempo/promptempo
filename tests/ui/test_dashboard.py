"""The dashboard's payload additions and the local endpoints behind the You, Accounts and Share pages."""
import datetime as dt
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from promptempo import core, db
from promptempo.analysis import insights
from promptempo.config import Config
from promptempo.share import publish
from promptempo.ui import export


def test_payload_additions(used):
    p = core.payload(used)
    # the solo runs listed for the dashboard must agree with the record on the Badges page and in `pt me`
    best = max(p["unattended"], key=lambda r: r[2])
    record = {r["id"]: r["value"] for r in p["insights"]["all"]["records"]}
    assert best[2] == 40 * 60 and record["solo"] == pytest.approx(best[2] / 3600, abs=0.01)
    assert p["sessions"][best[0]]["sid"] == "s1"
    assert len(p["prompts"]) == 24 and all(chars > 0 for _, _, chars in p["prompts"])       # every prompt once, with its length
    assert {a["id"] for a in p["game"]["axes"]} == {a["id"] for a in p["insights"]["all"]["persona"]["axes"]}


def test_tool_calls_are_split_by_model_and_account(used):
    p = core.payload(used)
    assert sum(r[4] for r in p["session_calls"]) == 41 + 6 == sum(r[3] for r in p["calls"])
    assert all(p["models"][m]["id"] == "claude-opus-5-5" and 0 <= a < len(p["accounts"]) and not edits for _, _, m, a, _, edits in p["session_calls"])
    assert all(p["accounts"][s["acct"]]["id"] for s in p["sessions"]) and p["account_changes"] == []


def test_what_if_prices_follow_the_pricer(used):
    """The rates sent to the page, applied the way Compare does, must give what the Pricer charges."""
    from promptempo.analysis import pricing, report
    pricer = pricing.Pricer(used, refresh=False)
    pricer.models["long-one"] = {"input": 1, "output": 4, "cache_read": 0.1, "long_context": {"threshold": 50_000, "input": 2, "output": 6, "cache_read": 0.2}}
    w = report.what_if(pricer, ["long-one", "claude-opus-5-5"])
    assert [m["id"] for m in w["models"][:2]] == ["long-one", "claude-opus-5-5"] and 50_000 in w["edges"]
    for m in w["models"]:
        for inp, out, cr, cw5, cw1, speed in [(10, 500, 40_000, 1000, 0, None), (50_000, 9, 0, 0, 0, None), (50_001, 9, 0, 0, 0, None), (10, 500, 90_000, 1000, 3000, None),
                                              (10, 500, 900_000, 1000, 3000, "fast")]:
            i, o, c, w5, w1 = m["rates"][sum(inp + cr + cw5 + cw1 > e for e in w["edges"])]
            mine = (inp * i + out * o + cr * c + cw5 * w5 + cw1 * w1) / 1e6 * (w["fast"] if speed else 1)
            assert mine == pytest.approx(sum(pricer.cost(m["id"], inp, out, cr, cw5, cw1, speed=speed)[0]), rel=1e-4)
    assert report.what_if(None, [])["models"] == []


def test_home_shows_the_same_numbers_as_pt_me(used):
    p, con = core.payload(used), db.connect()
    try:
        sent, told = (json.loads(json.dumps(x)) for x in (p["insights"]["all"], insights.cached(con, used)))
        assert sent == told
    finally:
        con.close()
    assert p["insights"]["all"]["level"]["cost"] == pytest.approx(sum(f[6] for f in p["facts"]), abs=0.01)


def test_prompt_lengths_respect_privacy(used):
    used.set("privacy.store_prompt_lengths", False)
    used.save()
    con = db.connect()
    from promptempo import privacy
    privacy.scrub(con, used)
    con.close()
    prompts = core.payload(used)["prompts"]
    assert len(prompts) == 24 and {chars for _, _, chars in prompts} == {None}


def test_every_new_endpoint_needs_the_token_and_the_right_host(api):
    today = dt.date.today().isoformat()
    calls = [("/api/share/kit", None), ("/api/login", None), ("/api/publish", {"handle": "x", "agreed": ["x"]}), (f"/api/insights?from={today}&to={today}", None), ("/api/accounts", {"id": "none:claude-code", "share": False})]
    for path, body in calls:
        assert api(path, body, token=None)[0] == 401
        assert api(path, body, token="wrong")[0] == 401
        assert api(path, body, Host="evil.example")[0] == 403
    assert Config().get("accounts") in ({}, None)            # none of those changed anything


def test_insights_for_a_range(api):
    y = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    status, got = api(f"/api/insights?from={y}&to={y}")
    assert status == 200 and got["period"]["prompts"] == 24 and got["persona"]["code"]
    for bad in ("from=nope&to=" + y, "to=" + y, f"from={y}&to=2020-01-01"):
        assert api("/api/insights?" + bad)[0] == 400


def test_account_changes(api):
    _, data = api("/api/data")
    aid = data["accounts"][0]["id"]
    assert "API prices" in api("/api/share/kit")[1]["text"]
    status, got = api("/api/accounts", {"id": aid, "name": "  Day job ", "plan_usd_month": 100, "share": False})
    row = next(a for a in got["accounts"] if a["id"] == aid)
    assert status == 200 and (row["label"], row["plan_usd_month"], row["share"], row["sync"]) == ("Day job", 100, False, False)      # a company only counts what you turn on
    assert Config().get("accounts")[aid]["share"] is False                       # saved, not just in memory
    _, data = api("/api/data")
    assert next(a for a in data["accounts"] if a["id"] == aid)["label"] == "Day job"
    # an account that doesn't count when sharing leaves the words to post too
    assert "API prices" not in api("/api/share/kit")[1]["text"]

    status, got = api("/api/accounts", {"id": aid, "name": None, "plan_usd_month": None, "share": True, "sync": True})
    row = next(a for a in got["accounts"] if a["id"] == aid)
    assert not row["named"] and row["plan_usd_month"] is None and row["share"] is True and row["sync"] is True


@pytest.mark.parametrize("change", [
    {"id": "acct:unknown", "name": "x"}, {"name": "x"}, {}, [], {"id": "REAL"}, {"id": "REAL", "name": 5}, {"id": "REAL", "name": "x" * 41},
    {"id": "REAL", "plan_usd_month": -1}, {"id": "REAL", "plan_usd_month": "100"}, {"id": "REAL", "plan_usd_month": True},
    {"id": "REAL", "share": "no"}, {"id": "REAL", "same_as": "acct:other"}])
def test_bad_account_changes_are_refused(api, change):
    aid = api("/api/data")[1]["accounts"][0]["id"]
    if isinstance(change, dict) and change.get("id") == "REAL":
        change = {**change, "id": aid}
    status, got = api("/api/accounts", change)
    assert status == 400 and got["error"]
    assert not Config().get("accounts")


def test_publishing_from_the_page_needs_a_look_first(api, used, monkeypatch):
    sent = []
    monkeypatch.setattr(publish, "call", lambda url, path, doc, *a, **k: sent.append(doc) or {"url": url + "/@ghostshift", "rank": 3, "of": 9})
    assert "offline" in api("/api/publish?handle=ghostshift")[1]["error"] and "offline" in api("/api/publish", {"handle": "ghostshift", "agreed": ["tools"]})[1]["error"]
    assert "offline" in api("/api/login", {"server": "https://promptempo.example"})[1]["error"]
    used.set("share.endpoint", "https://promptempo.example")
    used.save()
    assert api("/api/config", {"key": "privacy.offline", "value": False})[0] == 200
    look = api("/api/publish?handle=ghostshift")[1]
    assert look["handle"] == "ghostshift" and look["cost"] > 0 and "share per model" in look["also"]
    for agreed in (None, [], "yes", [p for p in look["parts"] if p != "months"]):
        assert api("/api/publish", {"handle": "ghostshift", "agreed": agreed})[0] == 400
    assert not sent
    assert api("/api/publish", {"handle": "ghostshift", "agreed": look["parts"]})[1]["rank"] == 3
    assert len(sent) == 1 and Config().get("share.published")["of"] == 9


def test_many_at_once_can_open_a_database_whose_views_changed(used):
    con = db.connect()
    for _ in range(5):
        con.execute("DROP VIEW run_log")
        con.execute("CREATE VIEW run_log AS SELECT 1 AS old")
        con.commit()
        with ThreadPoolExecutor(12) as pool:
            assert all(pool.map(lambda _: "run" in [c[0] for c in db.connect().execute("SELECT * FROM run_log").description], range(24)))


def test_static_export_holds_everything(used):
    if not export.web_built():
        pytest.skip("web app not built")
    page = export.html(core.payload(used))
    data = json.loads(re.search(r"window\.__PT_DATA__=(\{.*?\});window\.__PT_MODE__", page, re.S).group(1))
    assert {"insights", "types", "accounts", "game", "unattended", "prompts", "session_calls", "what_if"} <= set(data)
    assert "Closest to the next tier" in page and "src=\"./assets" not in page
    assert time.time() - data["generated_ts"] < 600
