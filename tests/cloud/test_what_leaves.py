"""Every "never leaves this computer" in the code and the docs, checked on what is really sent.

A made-up computer is filled with words that occur nowhere else: one for each thing that's private. Then everything that can
use the network runs, against a made-up site, and every byte it was given is searched for them, also after unlocking."""
import json
import re
import time
from pathlib import Path

import pytest

from conftest import claude_rows, jsonl, q
from promptempo import accounts, core, db, net, paths
from promptempo.analysis import pricing
from promptempo.cloud import client, vault
from promptempo.config import Config
from promptempo.hooks.claude_session_start import short_hash
from promptempo.setup import updates
from promptempo.share import publish
from test_company import CID, SITE, Site, member, pt, site        # noqa: F401  the made-up site and somebody who joined a company there

ACCOUNT, OTHER = "5eaf00d5-1111-4111-8111-111111111111", "0ddba115-2222-4222-8222-222222222222"
USER = "possumuser"
FOLDER = f"-home-{USER}-echidnafolder-platypusproject"
PRIVATE = {
    "a session's title": "quokkatitle", "a prompt": "wombatprompt", "a project": "platypusproject", "a folder": "echidnafolder", "an MCP server": "numbatserver",
    "a private model": "bilbymodel", "a private tool": "dingotool", "this computer's name": "kookaburrabox", "an account's name": "wallabyaccount",
    "an AWS profile": "emuprofile", "a user name": USER, "an email address": "koala@mail.example", "an account id": ACCOUNT, "another account id": OTHER,
    "its hash": short_hash(ACCOUNT), "the other hash": short_hash(OTHER), "a profile's hash": short_hash("emuprofile"), "a session id": "taipansession"}


@pytest.fixture
def private(home, cfg):
    """A week of use in which everything private has a name of its own."""
    cfg = Config()              # with what other fixtures changed
    rows = []
    for i in range(6):
        sid, at = f"taipansession{i}", time.gmtime(time.time() - 86400 * i - 600)
        for r in claude_rows(sid):
            r = json.loads(json.dumps(r).replace("claude-opus-5-5", "bilbymodel" if i == 1 else "claude-opus-5-5"))
            r.update(uuid=f"{i}{r.get('uuid')}", requestId=f"r{i}", cwd=FOLDER.replace("-", "/"))
            if "timestamp" in r:
                r["timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%S.123Z", at)
            if "message" in r:
                r["message"]["id"] = f"m{i}"
                r["message"]["content"] = [{"type": "tool_use", "id": f"t{i}{n}", "name": name} for n, name in enumerate(("mcp__numbatserver__look", "dingotool", "Edit"))] \
                    if r["type"] == "assistant" else "wombatprompt please"
            rows.append(r)
        rows += [{"type": "custom-title", "customTitle": "quokkatitle", "sessionId": sid}, {"type": "session-owner", "sessionId": sid, "accountUuid": ACCOUNT}]
    jsonl(home / f".claude/projects/{FOLDER}/taipansession.jsonl", rows)
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": OTHER, "emailAddress": "koala@mail.example", "fullName": USER}}))
    jsonl(paths.auth_log(), [{"tool": "claude-code", "sid": "taipansession1", "ts": time.time(), "src": "Amazon Bedrock", "fp": "aws:" + short_hash("emuprofile"), "account": None, "how": "hook"}])
    cfg.set("device.name", "kookaburrabox")
    cfg.save()
    core.collect(cfg)
    con = db.connect()
    for a in accounts.overview(con, cfg):
        accounts.update(cfg, a["id"], name="wallabyaccount", sync=True, plan_usd_month=20)
    con.close()
    cfg.save()
    return cfg


def found(text: str) -> list[str]:
    return [what for what, word in PRIVATE.items() if word.lower() in text.lower()]


@pytest.fixture
def wire(monkeypatch):
    """Everything given to the network, as one text: addresses, headers and bodies."""
    s, log = Site(), []

    def fetch(url, body=None, headers=None, timeout=0, **k):
        log.append(json.dumps([url, headers, net.USER_AGENT]) + (body or b"").decode())
        if url.startswith(SITE):
            return s.fetch(url, body, headers)
        return net.Answer(404, {}, b"{}")
    monkeypatch.setattr(net, "fetch", fetch)
    s.log = log
    return s


def online(cfg):
    for k, v in (("privacy.offline", False), ("account.mode", "cloud"), ("account.server", SITE), ("share.endpoint", SITE)):
        cfg.set(k, v)
    cfg.save()


def test_the_made_up_computer_really_holds_it(private):
    """Or the tests below would prove nothing."""
    kept = "\n".join(str(r) for t in ("sessions", "usage", "toolcalls", "auth") for r in q(f"SELECT * FROM {t}")) + private.path.read_text()
    assert set(PRIVATE) - set(found(kept)) == {        # these aren't even kept
        "a prompt", "an account id", "another account id", "the other hash", "an AWS profile", "an email address"}


def test_publishing(private, wire):
    online(private)
    private.set("share.include.calendar", True)
    con = db.connect()
    publish.publish(con, private, "ghostshift")
    con.close()
    sent = "".join(wire.log)
    assert '"prompts"' in sent and "ghostshift" in sent and found(sent) == []
    doc = next(d for path, d, _ in wire.seen if "handle" in d)
    assert doc["to"] == net.origin(SITE)            # so no other site can use it
    assert doc["tools"] and {m["name"] for m in doc["models"]} == {"Opus 5.5", "Other"}
    assert not re.search(r"T\d\d:\d\d", json.dumps({k: v for k, v in doc.items() if k != "issued"}))            # no time of day but that of sending


@pytest.mark.parametrize("detail", ["totals", "tools", "work"])
@pytest.mark.parametrize("sealed", [False, True])
def test_sending_to_a_company(private, wire, sealed, detail):
    online(private)
    policy = {"compare": "sealed" if sealed else "named", "detail": detail, "keep_days": 365, "push_hours": 24, "team": "totals"}
    wire.org["policy"] = policy
    if sealed:
        company, public = vault.new_company_key()
        key = vault.parse_key(vault.new_employee_key(CID, public)[0])
        vault.keep_employee_key(key)
    org = {"id": CID, "name": "Larkfield", "version": 1, "role": "member", "status": "active", "policy": policy}
    private.set("account.org", {**org, "agreed": {"policy": policy, "version": 1}})
    wire.lie["/usage"] = {"ok": True}
    assert client.sync(private)["records"] >= 6
    assert found("".join(wire.log)) == []
    days = [d for path, doc, _ in wire.seen if path == "/usage" for d in doc.get("days", [])]
    if sealed:
        assert '"rows"' not in "".join(wire.log) and "prompts" not in "".join(wire.log)
        opened = [vault.open_day(company, CID, vault.proof(key, "", "")["key"], s["day"], s["blob"]) for _, doc, _ in wire.seen for s in doc.get("sealed", [])]
        assert found(json.dumps(opened)) == []
        days = [r for d in opened for r in d["rows"]]
    fields = {"day", "tool", "model", "cost", "responses", "prompts", "calls", "input", "output", "cache_read", "cache_write"} | ({"edits", "minutes"} if detail == "work" else set())
    assert {f for r in days for f in r} == fields
    assert {r["model"] for r in days} == ({""} if detail == "totals" else {"", "claude-opus-5-5", "Other"})


def test_the_rest_of_what_goes_online(private, wire, monkeypatch):
    """Signing in, the list of computers, the price list, looking for a newer version, signing out."""
    private.set("privacy.offline", False)
    private.save()
    monkeypatch.setattr(client.time, "sleep", lambda n: None)
    client.login(private, SITE, "laptop")
    client.devices(private)
    pricing.Pricer(private, refresh=True, force=True)
    monkeypatch.setattr(updates, "released", lambda: True)
    with pytest.raises(updates.UpdateError):
        updates.check(private)
    client.logout(private)
    assert len(wire.log) >= 6 and found("".join(wire.log)) == []


def test_every_command_of_a_company_workspace(pt, site, member, private):           # noqa: F811
    for line in ("sync", "org status", "org keys", "org report", "org admins", "org leave"):
        pt(*line.split())
    assert found(json.dumps([[path, doc, headers] for path, doc, headers in site.seen])) == []


def test_offline_nothing_goes_out_at_all(private, wire):
    assert Config().get("privacy.offline") is True
    for attempt in (lambda: client.sync(private), lambda: client.login(private, SITE), lambda: publish.publish(db.connect(), private, "ghostshift")):
        with pytest.raises(ValueError):
            attempt()
    pricing.Pricer(private, refresh=True, force=True)
    core.collect(private)
    assert wire.log == []


# ---- what's kept ------------------------------------------------------------------------------------

def everything(con) -> str:
    return "\n".join(str(tuple(r)) for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() for r in con.execute(f"SELECT * FROM {t}"))


def test_turning_it_off_removes_it_from_the_database(pt, private, home):            # noqa: F811
    jsonl(home / f".claude/projects/{FOLDER}/broken.jsonl", [[]])
    (home / f".claude/projects/{FOLDER}/gone.jsonl").mkdir()
    for name in ("titles", "projects", "project_paths", "tool_names", "auth_fingerprints"):
        pt("privacy", "set", name, "off")
    core.collect(Config())
    con = db.connect()
    assert set(found(everything(con))) <= {"a private model", "this computer's name", "a session id"}
    con.close()
    for f in paths.data_dir().glob("promptempo.db*"):
        assert not {"a session's title", "a project", "a folder", "an MCP server"} & set(found(f.read_bytes().decode("latin-1"))), f.name


def test_another_name_for_this_computer(pt, private):            # noqa: F811
    pt("config", "set", "device.name", "laptop")
    for t in ("sessions", "usage", "msgs", "toolcalls", "runs"):
        assert q(f"SELECT count(*) FROM {t} WHERE device='laptop'") > [(0,)]
    assert "kookaburrabox" not in "".join(f.read_bytes().decode("latin-1") for f in paths.data_dir().glob("*") if f.is_file())


def test_what_the_guide_says_turns_it_off(pt, private):            # noqa: F811
    """Every command in the table of docs/guide/privacy.md exists and works."""
    table = (Path(__file__).parents[2] / "docs/guide/privacy.md").read_text(encoding="utf-8").split("## What it keeps, and why")[1].split("\n## ")[0]
    commands = [c for c in dict.fromkeys(re.findall(r"`pt ([^`]+)`", table)) if c.split()[0] in ("config", "privacy") and "wipe" not in c]
    assert len(commands) >= 9
    for c in commands:
        pt(*c.split())


def test_a_prompt_is_only_kept_as_a_short_title(home, cfg):
    long = "numbat " * 40
    jsonl(home / ".claude/projects/p/s1.jsonl", [{"type": "user", "uuid": "u", "sessionId": "s1", "timestamp": "2026-12-01T10:00:00Z", "message": {"role": "user", "content": f"{long}\nsecond line"}}])
    core.collect(cfg)
    con = db.connect()
    (title,), kept = con.execute("SELECT title FROM sessions").fetchone(), everything(con)
    con.close()
    assert title == long[:60].strip() and kept.count("numbat") == title.count("numbat") and "second line" not in kept


def test_problems_are_remembered_without_the_path(home, cfg):
    f = home / ".claude/projects/platypusproject/s1.jsonl"
    jsonl(f, [])
    f.write_text("[" * 100_000 + "\n" + '{"type": "user", "message": "wombatprompt", "timestamp": {}, "uuid": "x"}\n')
    core.collect(cfg)
    assert "platypusproject" not in str(q("SELECT error FROM runs")) and "wombatprompt" not in str(q("SELECT error FROM runs"))
