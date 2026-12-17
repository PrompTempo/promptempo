"""Signing in and company workspaces, from the commands down, against a made-up site that isn't always an honest one."""
import datetime as dt
import json
import sys
import time
from types import SimpleNamespace

import pytest

from conftest import q
from promptempo import cli, net, paths
from promptempo.cli import output
from promptempo.cloud import client, vault
from promptempo.config import Config
from promptempo.setup import schedule
from promptempo.share import keys

SITE = "https://promptempo.example"
CID = vault.b64u(b"x" * 12)
RULES = {"compare": "sealed", "detail": "work", "keep_days": 365, "push_hours": 24, "team": "totals"}


class Site:
    """Just enough of the server: it keeps what it's sent, checks signatures, and answers the way the real one does.
    `lie` holds answers to give instead, by address or by what's asked of the vault."""

    def __init__(self):
        self.org = {"id": CID, "name": "Larkfield", "version": 1, "role": "owner", "status": "active", "policy": dict(RULES)}
        self.seen, self.days, self.keys, self.lock, self.board, self.lie = [], [], [], {}, None, {}
        self.waiting = {"kind": "server", "code": "EEEE-FFFF-GGGG-HHHH", "added": "2026-12-02", "approved": False, "me": False}

    def fetch(self, url, body=None, headers=None, timeout=0):
        net.check_url(url)
        assert url.startswith(SITE + "/api/")
        path, doc = url.removeprefix(SITE).removeprefix("/api/v1"), json.loads(body)
        self.seen.append((path, doc, headers))
        if "/v1/" in url:
            assert keys.verify(doc)[0] and abs(dt.datetime.fromisoformat(doc["issued"]).timestamp() - time.time()) < 60
        answer = self.lie.get(doc.get("do")) or self.lie.get(path) or self.answer(path, doc)
        status, answer = answer if isinstance(answer, tuple) else (200, answer)
        return net.Answer(status, {}, answer if isinstance(answer, bytes) else json.dumps(answer).encode())

    def answer(self, path, doc):
        if path.endswith("/code"):
            return {"device_code": "d", "user_code": "ABCDEFGH", "verification_uri": SITE + "/device", "interval": 0, "expires_in": 60}
        if path.endswith("/token"):
            return {"access_token": "one-time-token"}
        if path == "/devices/list":
            return {"devices": [{**self.waiting, "code": "AAAA-BBBB-CCCC-DDDD", "approved": True, "me": True}, self.waiting]}
        if path == "/company":
            return self.org if doc["do"] == "look" else {"companies": [] if doc["do"] == "leave" else [self.org]}
        if path == "/vault":
            return self.vault(doc, doc["do"])
        if path == "/usage":
            self.days = ([] if doc["replace"] else self.days) + [{"key": doc["proof"]["key"], "day": s["day"], "blob": s["blob"]} for s in doc["sealed"]]
        return {"approved": True, "code": "AAAA-BBBB-CCCC-DDDD"}

    def vault(self, doc, do):
        mine = [k for k in self.keys if k["public"] == doc.get("key")]
        if do == "lock":
            self.lock = {"public": doc["public"], "me": {"public": doc["view"], "wrapped": doc["wrapped"]}}
        elif do == "issue":
            self.keys += [{**k, "revoked": False, "used_by": None} for k in doc["keys"]]
        elif do == "revoke":
            mine[0]["revoked"] = True
        elif do == "label":
            mine[0]["label"] = doc["label"]
        elif do == "open":
            return {"rows": self.days, "next": None}
        elif do == "team":
            self.board = doc
        elif do == "board" and not self.board:
            return 404, {"error": "no list yet"}
        elif do == "board":
            return {"made": self.board["made"], "blob": self.board["blob"], "wrapped": next(k["wrapped"] for k in self.board["keys"] if k["to"] == doc["reader"])}
        return {**self.lock, "keys": self.keys, "members": 1, "admins": [], "board": None}


@pytest.fixture
def site(used, monkeypatch):
    s = Site()
    monkeypatch.setattr(client.net, "fetch", s.fetch)
    monkeypatch.setattr(schedule, "status", lambda: "installed")            # nothing here sets up a real one
    monkeypatch.setattr(client, "time", SimpleNamespace(sleep=lambda n: None, time=time.time))
    used.set("privacy.offline", False)
    used.save()
    return s


@pytest.fixture
def pt(site, monkeypatch, capsys):
    """Run a command at a terminal, answering `say` to whatever it asks. Returns what it printed."""
    for console in (output.out, output.err):
        monkeypatch.setattr(console, "width", 300)

    def run(*argv, say="y", code=0):
        monkeypatch.setattr(sys, "stdin", SimpleNamespace(isatty=lambda: True))
        monkeypatch.setattr("builtins.input", lambda question="": say)
        capsys.readouterr()
        try:
            cli.main(list(argv))
        except SystemExit as e:
            assert e.code == code, capsys.readouterr().err
        else:
            assert code == 0, "it should have stopped"
        got = capsys.readouterr()
        return got.err if code else got.out
    return run


@pytest.fixture
def member(pt, site):
    """Signed in, the company key made and trusted here, one employee key issued and used to join on this same computer."""
    pt("login", "--server", SITE)
    site.org["policy"]["compare"] = "named"
    pt("org", "accept")
    site.org["policy"]["compare"] = "sealed"
    pt("org", "lock")
    key = next(ln for ln in pt("org", "issue", "Sam Rivera", "--team", "Product").splitlines() if ln.startswith("ptk_"))
    pt("org", "join", key, "--name", "Sam")
    pt("accounts", "1", "--sync", "yes")
    return key


# ---- signing in ------------------------------------------------------------------------------------

def test_signing_in_and_out(pt, site, sealed_off):
    assert "ABCD-EFGH" in pt("login", "--server", SITE)
    assert sealed_off == [SITE + "/device"]
    path, doc, headers = next(x for x in site.seen if x[0] == "/devices")
    assert headers["Authorization"] == "Bearer one-time-token" and set(doc) == {"kind", "v", "to", "issued", "type", "signature"}
    assert "one-time-token" not in "".join(p.read_text(errors="replace") for p in paths.data_dir().rglob("*") if p.is_file())
    assert Config().get("account.mode") == "cloud"
    assert "waiting for approval" in pt("devices")
    pt("devices", "approve", "eeee ffff gggg hhhh")
    assert site.seen[-1][1]["code"] == "EEEE-FFFF-GGGG-HHHH"
    pt("devices", "approve", "ZZZZ", code=1)
    assert "pt logout" in pt("privacy", "wipe", "--yes", code=1)
    pt("logout")
    assert Config().get("account.mode") == "local" and "not signed in" in pt("logout")


@pytest.mark.parametrize("answer, why", [
    ({"device_code": "d", "user_code": "ABCD", "verification_uri": "https://evil.example/device"}, "another site"),
    ({"device_code": "d", "user_code": "ABCD", "verification_uri": "javascript:alert(1)"}, "another site"),
    ({"device_code": 5, "user_code": ["x"], "verification_uri": None}, "can't sign you in"), (b"<html>", "didn't answer like"), (b"[" * 99_999, "didn't answer like"),
    ((500, {"message": "\x1b[2Jbroken"}), "broken"), ((404, b"nope"), "HTTP 404")])
def test_a_site_that_answers_oddly(pt, site, sealed_off, answer, why):
    site.lie["/api/auth/device/code"] = answer
    said = pt("login", "--server", SITE, code=1)
    assert why in said and "\x1b" not in said and sealed_off == []


@pytest.mark.parametrize("error, why", [("access_denied", "you said no"), ("expired_token", "took too long"), ("server_error", "sign-in failed")])
def test_not_signed_in_after_all(pt, site, error, why):
    site.lie["/api/auth/device/token"] = (400, {"error": error})
    assert why in pt("login", "--server", SITE, code=1) and Config().get("account.mode") == "local"


@pytest.mark.parametrize("server", ["http://promptempo.example", "ftp://x", "nonsense", "https://me:pw@promptempo.example"])
def test_only_a_safe_address(pt, site, server):
    assert "can't use" in pt("login", "--server", server, code=1) and site.seen == []


# ---- in a company, from making the key to opening the numbers ------------------------------------------

def test_the_whole_way(pt, site, member, tmp_path):
    assert "company key installed" in pt("org")
    assert "would send" in pt("sync", "--dry-run") and site.days == []
    assert "encrypted" in pt("sync")
    sent = json.dumps([d for p, d, _ in site.seen if p == "/usage"])
    assert len(site.days) == 1 and "claude" not in sent and "Sam" not in json.dumps([d for p, d, _ in site.seen if p == "/vault"])
    assert "nothing new" in pt("sync")
    log = pt("privacy", "log", "-v")
    assert '"encrypted": true' in log and "claude-opus-5-5" in log       # on this computer it's said what was inside

    report = pt("org", "report")
    assert "Sam Rivera" in report and "Product" in report and "left out" not in report
    people = json.loads(pt("org", "report", "--json"))["people"]
    assert people[0]["prompts"] == 24 and people[0]["cost"] == pytest.approx(q("SELECT sum(cost) FROM usage")[0][0], abs=0.01)
    assert pt("org", "report", "--csv").startswith("name,team,cost")
    assert "Everyone" in pt("org", "compare", "Sam Rivera")
    assert "no person or team" in pt("org", "compare", "Nobody", code=1)
    assert "works" in pt("org", "keys")

    assert "sent, for 1 computer" in pt("org", "board", "send")
    assert "Sam Rivera" in pt("org", "board")
    pt("offline")
    assert "Sam Rivera" in pt("org", "board")                             # the last list stays readable
    f = tmp_path / "locked.jsonl"
    top = {"promptempo": "locked numbers", "company": site.org, "days": 400, "made": dt.date.today().isoformat(), "public": site.lock["public"], "admins": [site.lock["me"]],
           "keys": site.keys, "members": 1}
    f.write_text("\n".join(map(json.dumps, [top, *site.days])))
    assert "Sam Rivera" in pt("org", "report", "--from", str(f))          # without the internet
    f.write_text("{}")
    assert "isn't a complete file" in pt("org", "report", "--from", str(f), code=1)

    pt("online", "--yes")
    pt("org", "team", "Sam Rivera", "Design")
    assert "Design" in pt("org", "keys")
    assert "key is off" in pt("org", "revoke", "sam rivera") and "no working key" in pt("org", "revoke", "Sam Rivera", code=1)
    pt("org", "leave")
    assert vault.employee_key(CID) is None and vault.trusted(CID) is None and Config().get("account.org") is None


def test_keys_written_to_a_file(pt, member, tmp_path):
    people, out = tmp_path / "people.csv", tmp_path / "keys.csv"
    people.write_text("name,team\nHana Sato,Design\n=cmd(),Ops\n")
    pt("org", "issue", "--file", str(people), "-o", str(out))
    lines = out.read_text().splitlines()
    assert len(lines) == 3 and "ptk_" in lines[1] and lines[2].startswith("'=cmd()")
    assert out.stat().st_mode & 0o077 == 0 or sys.platform == "win32"
    assert "already exists" in pt("org", "issue", "Ruth Vale", "-o", str(out), code=1)
    assert "already has a key" in pt("org", "issue", "Hana Sato", code=1)


# ---- a site that tries something ------------------------------------------------------------------------

def test_a_site_that_drops_the_encryption_gets_nothing(pt, site, member):
    pt("sync")
    n = len(site.days)
    site.org["policy"] = {**RULES, "compare": "named"}
    assert "nothing was sent" in pt("sync", code=1)
    assert len(site.days) == n and not [d for p, d, _ in site.seen if p == "/usage" and "days" in d]


def test_dropping_the_encryption_needs_a_new_yes_without_a_key_too(pt, site, member):
    pt("org", "forget-key")
    for shows in ("team", "anonymous", "named"):            # also where colleagues would see less than before
        site.org["policy"] = {**RULES, "compare": shows}
        assert "need your OK" in pt("sync", code=1)
    assert not [d for p, d, _ in site.seen if p == "/usage"]


def test_a_key_is_only_used_for_its_own_company(pt, site, member):
    for change in ({"id": vault.b64u(b"y" * 12)}, {"policy": {**RULES, "compare": "open"}}):
        site.lie["look"] = {**site.org, **change}
        assert "nothing was sent" in pt("org", "join", member, "--name", "Sam", code=1)


def test_a_swapped_company_key_is_noticed(pt, site, member):
    """The server puts in a key of its own, to read along or to be trusted by an admin."""
    pt("sync")
    theirs = vault.new_company_key()[1]
    site.lock["public"] = theirs
    assert "not trusted" in pt("org", "report", say="n", code=1)
    before = vault.trusted(CID)
    pt("sync")                              # days are still locked to the key that came from the company
    assert vault.trusted(CID) == before != theirs


def test_made_up_numbers_are_left_out(pt, site, member):
    """The server can add, repeat, move and swap blobs, but it can't make one up."""
    pt("sync")
    real = site.days[0]
    forged_key, forged_public = vault.new_employee_key(CID, site.lock["public"])
    forged = vault.lock_day(vault.parse_key(forged_key), "dev", "2026-12-01T00:00:00+00:00", real["day"], [{"day": real["day"], "cost": 9e6}])
    yesterday = (dt.date.fromisoformat(real["day"]) - dt.timedelta(days=1)).isoformat()
    site.days = [real, real, {**real, "day": yesterday}, {"key": forged_public, **forged}, {**real, "blob": real["blob"][:-6] + "AAAAAA"}, {"key": real["key"]}, 7, None]
    site.keys.append({"public": forged_public, "label": "made up", "revoked": False, "used_by": None})
    r = json.loads(pt("org", "report", "--json"))
    assert r["refused"] == 6 and len(r["people"]) == 1 and r["people"][0]["prompts"] == 24
    assert "not made by an admin" in pt("org", "keys")


def test_an_employee_can_only_speak_for_themselves(pt, site, member):
    """What's inside a signed day is still somebody else's input to the admin's computer."""
    key = vault.parse_key(member)
    day = dt.date.today().isoformat()

    def send(rows, **also):
        locked = vault.lock_day(key, "dev", "2026-12-01T00:00:00+00:00", day, rows, also)
        site.days = [{"key": site.keys[0]["public"], **locked}]
        return json.loads(pt("org", "report", "--json"))
    for rows in ([{"cost": -5}], [{"cost": 1e300}], [{"cost": "1"}], [{"cost": 1, "prompts": -1}], [7], "rows", [{"cost": True}], [{"cost": 1}] * 5001):
        assert send(rows)["refused"] == 1, rows
    r = send([{"cost": 1, "p": 99, "day": "2020-01-01", "tool": "\x1b[2Jx", "model": {"a": 1}, "name": "Boss", "extra": "x"}])
    assert r["refused"] == 0 and r["people"][0]["name"] == "Sam Rivera" and r["total"]["cost"] == 1 and "\x1b" not in json.dumps(r, ensure_ascii=False)


def test_rules_that_got_looser_stop_the_sending(pt, site, member):
    pt("sync")
    n = len([1 for p, *_ in site.seen if p == "/usage"])
    for change in ({"team": "tools"}, {"keep_days": 900}, {"push_hours": 1}):
        site.org["policy"] = {**RULES, **change}                          # with the version number left as it was
        assert "need your OK" in pt("sync", code=1)
    assert len([1 for p, *_ in site.seen if p == "/usage"]) == n
    pt("org", "accept")
    pt("sync")


@pytest.mark.parametrize("change", [{"policy": None}, {"policy": {**RULES, "compare": "everything"}}, {"policy": {**RULES, "keep_days": -1}}, {"id": "../x"}, {"name": 5},
                                    {"version": "1"}, {"policy": {**RULES, "push_hours": float("inf")}}])
def test_a_workspace_that_makes_no_sense(pt, site, member, change):
    site.lie["look"] = {**site.org, **change}
    assert "doesn't understand" in pt("org", "join", member, "--name", "Sam", code=1)


def test_an_old_list_is_not_taken_for_a_new_one(pt, site, member):
    pt("sync")
    pt("org", "board", "send")
    pt("org", "board")
    old = site.board
    vault.keep_board(CID, "2099-01-01T00:00:00+00:00", "2026-12-01T00:00:00", {"made": "later"})
    assert "older list" in pt("org", "board", code=1) and site.board is old


def test_nothing_is_sent_without_an_account_marked_for_work(pt, site, member):
    pt("accounts", "1", "--sync", "no")
    n = len(site.seen)
    assert "nothing to send" in pt("sync", code=1) and len(site.seen) == n


def test_sending_by_itself(site, member):
    cfg = Config()
    cfg.set("sync.enabled", False)
    assert client.auto(cfg) is None
    cfg.set("sync.enabled", True)
    cfg.save()
    assert client.auto(Config())["ok"] and client.auto(Config()) is None    # then at the pace the company asked for
    cfg = Config()
    cfg.set("privacy.offline", True)
    cfg.set("sync.last", None)
    with pytest.raises(ValueError, match="offline"):
        client.auto(cfg)


def test_the_log_of_what_was_sent_stays_small(site, monkeypatch):
    monkeypatch.setattr(client, "LOG_LIMIT", 3000)
    for i in range(50):
        client._remember(SITE, "/x", {"n": i, "signature": "s", "pad": "y" * 100}, 200)
    rows = client.sent(1000)
    assert client.log_path().stat().st_size < 3300 and rows[-1]["sent"] == {"n": 49, "pad": "y" * 100} and len(rows) > 5
