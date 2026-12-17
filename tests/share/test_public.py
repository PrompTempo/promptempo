"""What may be public, checked twice, and the keys that sign it."""
import json
import os
import time

import pytest

from conftest import claude_rows, jsonl
from promptempo import accounts, core, db
from promptempo.analysis import pricing
from promptempo.share import check, keys, profile, public, publish


@pytest.fixture
def doc(home, cfg):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    core.collect(cfg)
    return profile.build(db.connect(), cfg, "https://example.com", "ghostshift")


def changed(doc, **change):
    return keys.sign({**{k: v for k, v in doc.items() if k != "signature"}, **change}, "leaderboard")


def test_a_bug_that_adds_something_private_is_caught(doc):
    check.document(doc, time.time())
    model = [{"name": "acme-internal-finetune", "share": 1.0}]
    for change in ({"email": "a@b.example"}, {"models": model}, {"tools": [{"id": "claude-code", "name": "Sam's tool", "share": 1.0}]}, {"records": {**doc["records"], "project": "Larkfield"}},
                   {"badges": {**doc["badges"], "x": 1}}, {"windows": {k: {**w, "titles": ["x"]} for k, w in doc["windows"].items()}}, {"print": "1" * 167 + "x"}, {"handle": "a@b.example"}):
        with pytest.raises(ValueError):
            check.document(changed(doc, **change), time.time())


@pytest.mark.parametrize("value", [None, "1", -1, float("nan"), float("inf"), 1e300, True, [1], {}])
def test_numbers_that_are_not(doc, value):
    for path in (("windows", "all", "prompts"), ("streak", "current"), ("records", "parallel")):
        bad = json.loads(json.dumps(doc))
        at = bad
        for k in path[:-1]:
            at = at[k]
        at[path[-1]] = value
        with pytest.raises(ValueError):
            check.document(changed(bad), time.time())


def test_only_for_a_short_time(doc):
    for now in (time.time() + 2 * 86400, time.time() - 3600):
        with pytest.raises(ValueError, match="issue time"):
            check.document(doc, now)


def test_model_names():
    """Every model people can compare against has a public name. A company's own never does."""
    hidden = [m for m in pricing.bundled()["models"] if not public.is_public_model(m)]
    assert all(m.startswith(("mistral-code-", "mistral-vibe-cli-")) for m in hidden), hidden
    assert not [m for m in pricing.bundled()["compare"] if not public.is_public_model(m)]
    for name in ("claude-larkfield", "gpt-5-sam-rivera", "sam", "", None, 5, "gpt-5\n", "gpt-5 ", "claude-opus-5-5@eu", "gpt--5", "gpt-" + "5-" * 30, "ft:gpt-5", "\u0661-5"):
        assert not public.is_public_model(name), name


def test_names_that_give_you_away(home, monkeypatch):
    (home / ".gitconfig").write_text('[user]\n\tname = "Sam Rivera"\n\temail = riv.work@larkfield.example\n')
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"displayName": "Sammy", "emailAddress": "quill@x.example", "organizationName": "Larkfield"}}))
    for name in ("rivera", "sam", "Sam_Rivera", "xrivera1", "sammy-codes", "quill", "larkfield", "riv"):
        with pytest.raises(public.LooksPersonal):
            public.check_name(name)
    public.check_name("ghostshift")
    for junk in ("[]", "{", '{"oauthAccount": 5}', "[" * 99_999):
        (home / ".claude.json").write_text(junk)
        public.check_name("ghostshift")


def test_left_out_accounts_stay_out(doc, cfg):
    con = db.connect()
    cfg.set("share.include.models", False)
    cfg.set("share.include.cost", False)
    less = profile.build(con, cfg, "https://example.com", "ghostshift")
    assert "models" not in less and "level" in less and less["level"] is None and "cost" not in json.dumps(less)
    accounts.update(cfg, accounts.overview(con, cfg)[0]["id"], share=False)
    assert profile.build(con, cfg, "https://example.com", "ghostshift")["windows"]["all"]["prompts"] == 0


def test_a_link_back_to_another_site_is_not_used(doc, cfg, monkeypatch):
    cfg.set("privacy.offline", False)
    cfg.set("share.endpoint", "https://promptempo.example")
    for said in ("https://evil.example/@ghostshift", "javascript:alert(1)", None, 5):
        monkeypatch.setattr(publish, "call", lambda *a, said=said, **k: {"url": said})
        assert publish.publish(db.connect(), cfg, "ghostshift")["url"] == "https://promptempo.example/@ghostshift"


# ---- keys -------------------------------------------------------------------------------------------

@pytest.mark.skipif(os.name == "nt", reason="Windows has no such file modes: the folder is the user's own")
def test_keys_are_for_this_user_only(home):
    old = os.umask(0)
    try:
        keys.load_or_create()
    finally:
        os.umask(old)
    assert keys.key_dir().stat().st_mode & 0o777 == 0o700
    assert {p.stat().st_mode & 0o777 for p in keys.key_dir().iterdir()} == {0o600}


def test_a_key_is_never_made_twice(home):
    first = keys.load_or_create()[1]
    (keys.key_dir() / "device_ed25519.json").write_text('{"public_key": "somebody else\'s"}')
    again = keys.load_or_create()[1]
    assert again["public_key"] == first["public_key"] and again["fingerprint"] == first["fingerprint"]
    assert keys.load_or_create("leaderboard")[1]["public_key"] != first["public_key"]


def test_what_gets_signed():
    assert keys.canonical({"b": 34.0, "a": [1.5, -0.0, True, None, {"z": "caf\u00e9 \u4f60", "y": '"\n'}], "big": 2.0 ** 60}) \
        == '{"a":[1.5,0,true,null,{"y":"\\"\\n","z":"caf\u00e9 \u4f60"}],"b":34,"big":1.152921504606847e+18}'.encode()


def test_signatures_that_are_not(home):
    good = keys.sign({"a": 1.0})
    assert keys.verify(good)[0] and keys.verify(json.loads(json.dumps(good)))[0]
    other = keys.sign({"a": 9}, "leaderboard")["signature"]
    for bad in ({**good, "a": 2}, {**good, "b": 1}, {**good, "signature": other}, {**good, "signature": {**good["signature"], "key": other["key"]}}, {**good, "signature": None}, {}, [], None,
                *({**good, "signature": {**good["signature"], k: v}} for k in ("alg", "public_key", "sig") for v in ("", "x", "\u00e9", None, 5, "none"))):
        assert keys.verify(bad)[0] is False
