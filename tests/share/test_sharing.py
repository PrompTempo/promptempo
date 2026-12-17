"""What goes online and what doesn't: offline by default, the typed yes, and what a profile can hold."""
import datetime as dt
import json
import socket

import pytest

from conftest import claude_rows, jsonl
from promptempo import cli, core, db
from promptempo.analysis import pricing
from promptempo.cloud import client
from promptempo.config import Blocked, Config
from promptempo.share import card, check, poster, profile, publish, wrapped

SECRETS = ("Fixing the bug", "Proj", "fix the bug", "subagent task", "test-box", "s1")      # from the sample log


@pytest.fixture
def used(home, cfg):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    core.collect(cfg)
    return cfg


@pytest.fixture
def online(used):
    used.set("privacy.offline", False)
    used.set("share.endpoint", "https://promptempo.example")
    used.save()
    return used


# ---- offline ------------------------------------------------------------------------------

def test_offline_by_default_and_everything_local_works(home, cfg, monkeypatch):
    def no(*a, **k):
        raise AssertionError("something tried to use the network")
    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, no)
    monkeypatch.setattr(socket, "getaddrinfo", no)
    cfg.set("pricing.endpoints", [{"name": "litellm", "url": "https://prices.example/x.json", "format": "litellm", "enabled": True}])
    assert cfg.get("privacy.offline") is True
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    core.collect(cfg)
    con = db.connect()
    assert con.execute("SELECT total(cost) FROM usage").fetchone()[0] > 0          # priced without a download
    assert poster.render(con, cfg, "summary", start="2026-11-01", end="2026-11-15", theme="light")[:4] == b"\x89PNG"
    assert wrapped.render(wrapped.facts(con, cfg, 2026, today=dt.date(2026, 12, 17)))[:4] == b"\x89PNG"
    assert card.verify(card.build(con, cfg, "all"))["valid"]
    cfg.set("share.endpoint", "https://promptempo.example")
    for go in (lambda: client.login(cfg, "https://promptempo.example"), lambda: client.devices(cfg), lambda: publish.publish(con, cfg, "ghostshift")):
        with pytest.raises(Blocked):
            go()


def test_import_prices_by_hand(cfg, tmp_path):
    f = tmp_path / "prices.json"
    f.write_text(json.dumps({"models": {"my-model": {"input": 2, "output": 8, "cache_read": 0.2}}}))
    assert pricing.import_file(cfg, f)[1] == 1
    assert pricing.Pricer(Config()).resolve("my-model")[0] == "my-model"
    for bad in ("nope", "{}", json.dumps({"models": {"x": {"input": "free"}}})):
        f.write_text(bad)
        with pytest.raises(ValueError):
            pricing.import_file(cfg, f)


# ---- publishing ------------------------------------------------------------------------------

def test_publishing_takes_a_typed_yes(online, monkeypatch):
    sent = []
    monkeypatch.setattr(publish, "call", lambda url, path, doc, *a, **k: sent.append(doc) or {"url": url + "/@ghostshift"})

    class Terminal:
        def __init__(self, is_one):
            self.isatty = lambda: is_one

    def run(*more):
        cli.main(["publish", "--handle", "ghostshift", *more])
    monkeypatch.setattr("sys.stdin", Terminal(False))
    with pytest.raises(SystemExit):
        run()
    monkeypatch.setattr("sys.stdin", Terminal(True))
    for answer in ("", "y", "no"):
        monkeypatch.setattr("builtins.input", lambda *_, a=answer: a)
        run()
    with pytest.raises(SystemExit):
        run("--yes")                            # there's no way to skip it
    assert not sent
    monkeypatch.setattr("builtins.input", lambda *_: "yes")
    run()
    assert len(sent) == 1


def test_automatic_publishing_stops_at_new_kinds_of_data(online, monkeypatch):
    sent = []
    monkeypatch.setattr(publish, "call", lambda url, path, doc, *a, **k: sent.append(doc) or {"url": url})
    con = db.connect()
    publish.publish(con, online, "ghostshift")
    online.set("share.auto_publish", True)
    online.set("share.published", {**online.get("share.published"), "at": 0})
    publish.auto(con, online)
    assert len(sent) == 2
    online.set("share.published", {**online.get("share.published"), "at": 0})
    online.set("share.agreed", [p for p in online.get("share.agreed") if p != "months"])
    with pytest.raises(client.CloudError, match="months"):
        publish.auto(con, online)
    assert len(sent) == 2


def test_nothing_private_is_in_what_gets_sent(online):
    con = db.connect()
    online.set("share.include.calendar", True)
    doc = profile.build(con, online, "https://example.com", "ghostshift")
    rows, _ = client.build_days(con, online, {"policy": {"detail": "work", "keep_days": 730}})
    for text in (json.dumps(doc), json.dumps(rows), json.dumps(card.build(con, online, "all"))):
        assert not [s for s in SECRETS if f'"{s}"' in text or (len(s) > 2 and s in text)], text
    assert set(doc) == {"kind", "v", "to", "issued", "handle", "crew", "type", "lean", "level", "streak", "since", "badges", "records", "windows", "app",
                        "tools", "models", "print", "months", "calendar", "signature"}


def test_months_add_up_and_the_board_checks_them(online):
    doc = profile.build(db.connect(), online, "https://example.com", "ghostshift")
    w, (m,) = doc["windows"]["all"], doc["months"]
    assert m["month"] == "2026-11" and m["tokens"] == w["tokens"] == w["input"] + w["output"] + w["cache_read"] + w["cache_write"]
    now = dt.datetime.now().timestamp()
    check.profile(doc, now)
    for change in (lambda d: d["months"][0].update(tokens=d["months"][0]["tokens"] + 5), lambda d: d["windows"]["all"].update(input=0)):
        bad = json.loads(json.dumps({k: v for k, v in doc.items() if k != "signature"}))
        change(bad)
        with pytest.raises(ValueError):
            check.profile(profile.keys.sign(bad, "leaderboard"), now)


def test_wrapped_says_what_the_plan_gave(used):
    used.set("insights.plan_usd_month", 20)
    f = wrapped.facts(db.connect(), used, 2026, today=dt.date(2026, 12, 17))
    assert f["plan"]["usd_month"] == 20 and f["plan"]["months"] == 2 and f["plan"]["value"] == round(f["cost"], 2)
    assert wrapped.words(f)[0] == "My $20/month subscription gave me" and "2026" in wrapped.words(f)[2]
    with pytest.raises(ValueError):
        wrapped.facts(db.connect(), used, 2025, today=dt.date(2026, 12, 17))


def test_taking_it_down_also_needs_the_internet(online, monkeypatch):
    online.set("privacy.offline", True)
    monkeypatch.setattr(client.net, "fetch", lambda *a, **k: pytest.fail("went online"))
    with pytest.raises(ValueError, match="offline"):
        publish.unpublish(online)
