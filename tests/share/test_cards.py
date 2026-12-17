"""Signed cards and posters."""
import json

from conftest import claude_rows, jsonl
from promptempo import core, db, icons
from promptempo.analysis import personas
from promptempo.share import card, flex, poster


def test_cards_sign_verify_tamper(home, cfg):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    core.collect(cfg)
    con = db.connect()
    c = card.build(con, cfg, start="2026-11-01", end="2026-11-30")
    assert c["stats"]["responses"] == 1 and c["stats"]["prompts"] == 1
    assert card.verify(c)["valid"]
    # a browser round trip (JSON.parse + JSON.stringify) writes 34.0 as 34; the card must still verify
    c["stats"]["peak_day"] = {"date": "2026-11-10", "cost": 34.0}
    signed = card.keys.sign({k: v for k, v in c.items() if k != "signature"})
    js_style = json.loads(json.dumps(signed).replace("34.0", "34"))
    assert card.verify(js_style)["valid"]
    c["stats"]["cost"] = 9999
    assert not card.verify(c)["valid"]


def test_posters_render(home, cfg):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    core.collect(cfg)
    con = db.connect()
    for t in poster.TEMPLATES:
        png = poster.render(con, cfg, t, start="2026-11-01", end="2026-11-15", theme="light")
        assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_every_icon_can_be_drawn():
    for name in icons.shapes():
        points = [p for line in icons.strokes(name) for p in line]
        assert len(points) > 1 and all(-1 <= v <= 25 for p in points for v in p), name


def test_previews_of_the_vibe_types():
    """The site makes its files with this."""
    for code in (None, *personas.TYPES):
        assert flex.type_card(code).startswith(b"\x89PNG")
