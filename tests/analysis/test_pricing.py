"""The price list: every maker covered, prices by date and by request size, and names as tools write them."""
import datetime as dt
import importlib.util
import json
from pathlib import Path

import pytest

from promptempo.analysis import pricing, report

ROOT = Path(__file__).resolve().parents[2]
day = lambda s: dt.datetime.fromisoformat(s + "T12:00:00+00:00").timestamp()


@pytest.fixture
def p(cfg):
    return pricing.Pricer(cfg, refresh=False)


def test_the_bundled_list_covers_the_makers(p):
    makers = {m["provider"] for m in p.models.values()}
    assert {"anthropic", "openai", "google", "xai", "mistral", "deepseek", "moonshot", "zai", "dashscope", "minimax", "cursor", "microsoft"} <= makers
    assert len(p.models) > 150
    for name, m in p.models.items():
        assert name == name.lower() and m["input"] > 0 and m["output"] > 0, name          # unknown is left out, never free
        assert 0 <= m.get("cache_read", 0) <= m["input"], name
        sizes = [s["threshold"] for s in pricing.steps(m)]
        assert sizes == sorted(set(sizes)) and all(s["input"] >= m["input"] for s in pricing.steps(m)), name
    b = pricing.bundled()
    assert set(b["compare"]) | set(b["aliases"].values()) <= set(p.models)


@pytest.mark.parametrize("written, key", [
    ("claude-opus-5-5", "claude-opus-5-5"), ("claude-opus-5.5", "claude-opus-5-5"), ("anthropic/claude-opus-5-5", "claude-opus-5-5"),
    ("us.anthropic.claude-opus-5-5-v1:0", "claude-opus-5-5"), ("claude-opus-5-5@20260901", "claude-opus-5-5"), ("claude-sonnet-4-20250514", "claude-sonnet-4"),
    ("claude-sonnet-4-5-20250929", "claude-sonnet-4-5"), ("openai/gpt-5.4-2026-03-05", "gpt-5.4"), ("gpt-5-codex-high", "gpt-5-codex"),
    ("gpt-6.2-astra-law", "gpt-6.2-astra"), ("gemini-4-argon-trial", "gemini-4-argon"), ("gemini-3-flash-a", "gemini-3-flash-preview"),
    ("gemini-2.5-pro-preview-05-06", "gemini-2.5-pro"), ("qwen3-coder-plus-2025-07-22", "qwen3-coder-plus"), ("z-ai/glm-5.4", "glm-5.4"), ("MiniMax-M4", "minimax-m4"),
    ("claude-opus-5-7", None), ("claude-opus-5.7", None), ("gpt-5.9", None), ("gpt-4.5-preview", None), ("glm-5.9-air", None)])     # a newer version isn't the old one
def test_names_as_tools_write_them(p, written, key):
    assert p.resolve(written)[0] == key


def test_a_price_change_leaves_older_usage_alone(p):
    cost = lambda model, when: p.cost(model, 1_000_000, 0, 0, 0, 0, ts=day(when))[0][0]
    assert (cost("gemini-4-argon", "2026-11-30"), cost("gemini-4-argon", "2026-12-01")) == (2, 4)
    assert (cost("gemini-3.8-flash", "2026-12-31"), cost("gemini-3.8-flash", "2027-01-01")) == (0.75, 1.5)


def test_long_requests_cost_more(p):
    cost = lambda model, inp: round(p.cost(model, inp, 0, 0, 0, 0)[0][0] / inp * 1e6, 6)
    assert [cost("gpt-6.3-astra", n) for n in (272_000, 272_001)] == [8, 16]
    assert [cost("qwen3-coder-plus", n) for n in (32_000, 32_001, 128_001, 256_001)] == [1, 1.8, 3, 6]
    assert p.cost("gpt-6.3-astra", 10, 0, 300_000, 0, 0)[0][2] == pytest.approx(0.3 * 0.8)      # cached tokens count towards the size


def test_your_own_price_beats_dates_and_steps(cfg):
    cfg.set("pricing.overrides", {"gemini-4-argon": {"input": 1, "output": 2}, "gpt-6.3-astra": {"input": 3, "output": 4}, "kimi-k3": {"input": 1, "output": 2}})
    p = pricing.Pricer(cfg, refresh=False)
    assert p.cost("gemini-4-argon", 1_000_000, 0, 0, 0, 0, ts=day("2026-11-01"))[0][0] == 1
    assert p.cost("gpt-6.3-astra", 1_000_000, 0, 0, 0, 0)[0][0] == 3
    assert p.cost("kimi-k3", 0, 0, 0, 1_000_000, 0)[0][3] == 1.25


def test_reading_the_public_list():
    per = lambda i, o, **more: {"input_cost_per_token": i / 1e6, "output_cost_per_token": o / 1e6, **more}
    m = pricing.from_litellm({
        "sample_spec": {}, "reseller/claude-x-1": per(9, 9, litellm_provider="reseller"), "claude-x-1": per(1, 5, litellm_provider="anthropic"),
        "dashscope/claude-x-1": per(7, 7, litellm_provider="dashscope"),
        "gpt-x": per(2, 8, litellm_provider="openai", input_cost_per_token_above_272k_tokens=4e-6, output_cost_per_token_above_272k_tokens=12e-6,
                     input_cost_per_token_above_272k_tokens_priority=9e-6, cache_creation_input_token_cost=2.5e-6),
        "dashscope/qwen-x": {"litellm_provider": "dashscope", "tiered_pricing": [{"range": [0, 32000], "input_cost_per_token": 1e-6, "output_cost_per_token": 5e-6},
                                                                                {"range": [32000, 1e6], "input_cost_per_token": 2e-6, "output_cost_per_token": 9e-6}]},
        "moonshot/kimi-x": per(3, 15, litellm_provider="moonshot", cache_creation_input_token_cost=3e-6), "zai/glm-x": per(1, 3, litellm_provider="zai", cache_creation_input_token_cost=0),
        "chatgpt/nothing": {"litellm_provider": "chatgpt", "mode": "responses"}})["models"]
    assert m["claude-x-1"] == {"input": 1, "output": 5, "provider": "anthropic"}
    assert m["gpt-x"] == {"input": 2, "output": 8, "provider": "openai", "long_context": [{"threshold": 272_000, "input": 4, "output": 12}]}
    assert m["qwen-x"]["long_context"] == [{"threshold": 32_000, "input": 2, "output": 9}]
    assert m["kimi-x"]["cache_write"] == 3 and m["glm-x"]["cache_write"] == 1       # no surcharge, but still input
    assert "nothing" not in m


def test_compare_offers_a_short_list(p):
    w = report.what_if(p, ["qwen3-coder-plus"])
    assert w["models"][0]["id"] == "qwen3-coder-plus" and len(w["models"]) <= 25 and {32_000, 272_000} <= set(w["edges"])


def test_the_builder_leaves_out_what_it_cannot_price():
    spec = importlib.util.spec_from_file_location("build_prices", ROOT / "scripts/build_prices.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    raw = {name: {"input_cost_per_token": 1e-6, "output_cost_per_token": 2e-6, "litellm_provider": pricing.maker(name)} for name in [*b.COMPARE, *b.ALIASES.values()]}
    raw |= {"gpt-9": {"input_cost_per_token": 0, "output_cost_per_token": 0, "litellm_provider": "openai"},
            "gpt-8-audio": {"input_cost_per_token": 1e-6, "output_cost_per_token": 1e-6, "litellm_provider": "openai"},
            "azure/gpt-7": {"input_cost_per_token": 1e-6, "output_cost_per_token": 1e-6, "litellm_provider": "azure"},
            "gpt-6-luna-2026-10-01": raw["gpt-6-luna"]}
    made = b.build(raw)["models"]
    assert not {"gpt-9", "gpt-8-audio", "gpt-7", "gpt-6-luna-2026-10-01"} & set(made) and "gpt-6-luna" in made


def test_pricing_resolution(cfg):
    p = pricing.Pricer(cfg, refresh=False)
    assert p.resolve("claude-opus-5-5") == ("claude-opus-5-5", "exact")
    assert p.resolve("gemini-3.8-flash-n") == ("gemini-3.8-flash", "prefix")
    assert p.resolve("gemini-pro-default") == ("gemini-3.1-pro-preview", "alias")
    assert p.resolve("claude-opus-5") == ("claude-opus-5", "exact")       # not confused with opus-5-5
    assert p.resolve("totally-unknown") == (None, None)
    small, _ = p.cost("claude-haiku-5-5", 1000, 0, 0, 0, 0)
    big, _ = p.cost("claude-haiku-5-5", 200_000, 0, 0, 0, 0)
    assert small[0] == pytest.approx(1000 * 0.10 / 1e6) and big[0] == pytest.approx(200_000 * 0.50 / 1e6)  # long-context tier
    fast, _ = p.cost("claude-opus-5-5", 0, 1_000_000, 0, 0, 0, speed="fast")
    assert fast[1] == pytest.approx(40.0)


def test_overrides_and_litellm_merge(cfg):
    cfg.set("pricing.overrides", {"claude-opus-5-5": {"input": 1, "output": 2}})
    p = pricing.Pricer(cfg, refresh=False)
    assert p.models["claude-opus-5-5"]["input"] == 1 and p.models["claude-opus-5-5"]["cache_read"] == 0.20   # field-wise merge
    lit = pricing.from_litellm({
        "deepinfra/foo-1": {"input_cost_per_token": 9e-6, "output_cost_per_token": 9e-6, "litellm_provider": "deepinfra"},
        "foo-1": {"input_cost_per_token": 1e-6, "output_cost_per_token": 2e-6, "litellm_provider": "openai"},
        "sample_spec": {}})
    assert lit["models"]["foo-1"]["input"] == pytest.approx(1.0)


NAN, INF = float("nan"), float("inf")


@pytest.mark.parametrize("bad", [{"input": -1}, {"input": NAN}, {"output": INF}, {"input": "1"}, {"input": True}, {}, None, 7, [], {"input": 1, "long_context": {"threshold": 0, "input": 1}},
                                 {"input": 1, "long_context": [{"threshold": 9, "input": -1}]}, {"input": 1, "long_context": "x"}, {"input": 1, "until": [{"before": "soon", "input": 1}]},
                                 {"input": 1, "until": [{"before": "2026-12-01"}]}, {"input": 1, "until": {"before": "2026-12-01", "input": 1}}, {"input": 1, "until": [None]}, {"cache_write_1h": 1e9}])
def test_a_bad_entry_is_skipped_and_the_rest_kept(cfg, tmp_path, bad):
    """The same check for a list that was downloaded and for one imported by hand."""
    good = {"input": 1, "output": 2, "cache_read": 0.1, "cache_write": 1.25, "cache_write_1h": 2, "provider": "acme", "long_context": {"threshold": 200_000, "input": 2},
            "until": [{"before": "2026-12-01", "input": 3}], "note": "not ours"}
    f = tmp_path / "list.json"
    f.write_text(json.dumps({"models": {"Good": good, "bad": bad}, "aliases": {"g": "good", "h": 5}}))
    assert pricing.import_file(cfg, f) == ("imported", 1)
    p = pricing.Pricer(cfg, refresh=False)
    assert "bad" not in p.models and p.resolve("g")[0] == "good" and "note" not in p.models["good"]
    assert p.cost("good", 1e6, 0, 0, 0, 0, ts=day("2026-12-05")) is not None
    f.write_text(json.dumps({"models": {"bad": bad}}))
    with pytest.raises(ValueError, match="no price"):
        pricing.import_file(cfg, f)


def test_everything_in_our_own_list_passes_the_check():
    ours = pricing.bundled()
    assert pricing.checked(ours)["models"].keys() == ours["models"].keys()
