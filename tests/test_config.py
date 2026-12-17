"""Settings: the person's file, and the ones a company fixed."""
import json

import pytest

from promptempo import managed, paths
from promptempo.config import Blocked, Config


def test_only_what_differs_is_written(cfg):
    cfg.set("privacy.store_titles", False)
    cfg.save()
    assert json.loads(cfg.path.read_text())["privacy"] == {"store_titles": False}
    assert Config().get("privacy.store_titles") is False and Config().get("privacy.offline") is True


@pytest.mark.parametrize("text", ["{", "[]", '"x"', "[" * 100_000])
def test_a_broken_file_stops_with_a_reason(home, text):
    paths.config_path().write_text(text)
    with pytest.raises(SystemExit, match="config file"):
        Config()


def test_a_file_from_an_older_version(home):
    """Settings this version doesn't know stay in the file, and a group that became something else doesn't crash."""
    paths.config_path().write_text(json.dumps({"server": {"admin": "x"}, "share": {"handle": "ghostshift", "endpoint": "https://old.example"}, "sources": None}))
    cfg = Config()
    assert cfg.get("share.handle") == "ghostshift" and cfg.get("sources.disabled", []) == [] and cfg.get("privacy.offline") is True
    cfg.save()
    assert json.loads(cfg.path.read_text())["server"] == {"admin": "x"}


def test_company_settings_win_and_lock(home):
    managed.location().write_text(json.dumps({"company": "Acme", "settings": {"privacy.store_titles": False}, "block": ["publish", "updates"]}))
    cfg = Config()
    cfg.set("privacy.offline", False)
    assert cfg.get("privacy.store_titles") is False
    with pytest.raises(Blocked, match="Acme"):
        cfg.set("privacy.store_titles", True)
    for feature, ok in (("publish", False), ("updates", False), ("prices", True)):
        if ok:
            cfg.allow(feature)
        else:
            with pytest.raises(Blocked, match="Acme"):
                cfg.allow(feature)


@pytest.mark.parametrize("text", ["{", "[]", '{"block": ["everything"]}', '{"settings": 3}'])
def test_unreadable_company_settings_stop_the_app(home, text):
    managed.location().write_text(text)
    with pytest.raises(SystemExit, match="company's settings"):
        Config()


def test_offline_blocks_everything_but_cards(cfg):
    for feature in managed.FEATURES:
        if feature != "cards":
            with pytest.raises(Blocked, match="pt online"):
                cfg.allow(feature)
    cfg.allow("cards")


def test_saving_leaves_other_changes_alone(cfg):
    """The dashboard can be open for days while somebody types `pt offline` in a terminal."""
    cfg.set("privacy.offline", False)
    cfg.save()
    old = Config()
    other = Config()
    other.set("privacy.offline", True)
    other.set("privacy.store_titles", False)
    other.save()
    old.set("share.include.cost", False)
    old.save()
    for c in (old, Config()):
        assert c.get("privacy.offline") is True and c.get("privacy.store_titles") is False and c.get("share.include.cost") is False
