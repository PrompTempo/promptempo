#!/usr/bin/env python3
"""Make src/promptempo/data/prices.json, the price list the app ships with.

    .venv/bin/python scripts/build_prices.py            # download the public list
    .venv/bin/python scripts/build_prices.py list.json  # or use a copy of it

Prices come from LiteLLM's public list (MIT licence), and only from the entry of the company that makes the
model. BY_HAND holds what that list lacks, read from the makers' own price pages. Everything that
changed is printed, so check it against those pages before you keep it.
"""
import datetime as dt
import json
import re
import sys
import urllib.request
from pathlib import Path

from promptempo.analysis import pricing

OUT = Path(__file__).resolve().parent.parent / "src/promptempo/data/prices.json"
NOT_FOR_CODING = re.compile(r"audio|voice|tts|image|vision|video|live|transcribe|translate|robotics|search|deep-research|computer-use|omni|-vl-|\dv(-|$)"
                            r"|healthcare|-law|cyber|rosalind|daybreak|beta|experimental|-exp|gv2|multi-agent|contributor|realtime|banana|customtools|gemma|tiny|gpt-3|^gemini.*latest")
DATED = re.compile(r"-(\d{8}|\d{6}|\d{4}-\d\d-\d\d|\d{4}|latest)$")


def price(i, o, cache, maker, **more):
    return {"input": i, "output": o, "cache_read": cache, "provider": maker, **more}


FLASH = price(1.5, 7.5, 0.15, "google", until=[{"before": "2027-01-01", "input": 0.75, "output": 3.75, "cache_read": 0.075}])
BY_HAND = {
    # platform.claude.com/docs/en/about-claude/pricing
    "claude-opus-4-1": price(15, 75, 1.5, "anthropic"), "claude-opus-4": price(15, 75, 1.5, "anthropic"), "claude-sonnet-4": price(3, 15, 0.3, "anthropic"),
    # no longer on that page; the public list still has them under Amazon Bedrock
    "claude-3-7-sonnet": price(3, 15, 0.3, "anthropic"), "claude-3-5-sonnet": price(3, 15, 0.3, "anthropic"), "claude-3-5-haiku": price(0.8, 4, 0.08, "anthropic"),
    # ai.google.dev/gemini-api/docs/pricing: prices that change on a set day
    "gemini-3.8-flash": FLASH, "gemini-3.6-flash": FLASH,
    "gemini-4-argon": price(4, 20, 0.2, "google", until=[{"before": "2026-12-01", "input": 2, "output": 10, "cache_read": 0.1}]),
    # platform.minimax.io/docs/guides/pricing-paygo
    "minimax-m4": price(0.8, 3.1, 0.05, "minimax"), "minimax-m4-highspeed": price(1.6, 6.2, 0.1, "minimax"),
    # docs.z.ai/guides/overview/pricing: cache prices and models the public list lacks
    "glm-5.3-flashx": price(0.37, 1.25, 0.075, "zai"), "glm-4.7-flashx": price(0.07, 0.4, 0.01, "zai"), "glm-4.5": price(0.6, 2.2, 0.11, "zai"),
    "glm-4.5-air": price(0.2, 1.1, 0.03, "zai"), "glm-4.5-x": price(2.2, 8.9, 0.45, "zai"), "glm-4.5-airx": price(1.1, 4.5, 0.22, "zai"),
    # cursor.com/docs/models-and-pricing
    "composer-2.5": price(0.5, 2.5, 0.2, "cursor"), "composer-2.5-fast": price(3, 15, 0.5, "cursor"),
}
ALIASES = {
    "gemini-pro-default": "gemini-3.1-pro-preview", "gemini-pro-agent": "gemini-3.1-pro-preview", "gemini-3.1-pro": "gemini-3.1-pro-preview",
    "gemini-3-flash": "gemini-3-flash-preview", "unknown-antigravity": "gemini-3.8-flash",
}
# Offered on the Compare page next to the models somebody used
COMPARE = ["claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna",
           "gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen", "gemini-3.8-flash", "grok-4.7", "kimi-k3.1-pro", "glm-5.4", "qwen4-max", "deepseek-v4-pro",
           "deepseek-flash", "minimax-m4", "mistral-large-4"]


def same(a: dict, b: dict) -> bool:
    return all(a.get(k) == b.get(k) for k in ("input", "output", "cache_read", "long_context", "until"))


def covered(dated: dict, plain: dict) -> bool:
    """The plain name gives the same price. Older dated entries often just lack the cache price."""
    bare = lambda p: [{k: v for k, v in s.items() if k in ("threshold", "input", "output")} for s in [p, *pricing.steps(p)]]
    return bare(dated) == bare(plain) and dated.get("cache_read") in (None, plain.get("cache_read"))


def build(raw: dict) -> dict:
    models = {}
    for name, p in pricing.from_litellm(raw)["models"].items():
        maker = pricing.maker(name)
        if maker and p["provider"] == maker and p["input"] > 0 and p["output"] > 0 and not NOT_FOR_CODING.search(name):
            models[name] = {**p, "provider": {"gemini": "google", "github_copilot": "microsoft"}.get(maker, maker)}
    models |= BY_HAND
    for name in sorted(models, key=len, reverse=True):      # a dated name is found through the plain one when they cost the same
        plain = DATED.sub("", name)
        if plain != name and plain in models and covered(models[name], models[plain]):
            del models[name]
    if missing := [m for m in [*COMPARE, *ALIASES.values()] if m not in models]:
        sys.exit(f"No price for {', '.join(missing)}: update COMPARE or ALIASES")
    return {
        "format": "promptempo", "version": 2, "updated": dt.date.today().isoformat(),
        "note": "USD per million tokens, from the makers' own prices. cache_read is per million cached input tokens. long_context applies once a request's input "
                "(uncached + cache read + cache write) exceeds threshold, until to usage before that day. Mostly from LiteLLM's list, see LITELLM_LICENSE.",
        "rules": {"cache_write_5m": 1.25, "cache_write_1h": 2.0, "fast": 2.0},
        "models": dict(sorted(models.items(), key=lambda kv: (kv[1]["provider"], kv[0]))), "aliases": ALIASES, "compare": COMPARE,
    }


def write(data: dict) -> str:
    """One model per line, so a price change is a one-line diff."""
    lines = [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in data.items() if k != "models"]
    models = ",\n".join(f"    {json.dumps(k)}: {json.dumps(v)}" for k, v in data["models"].items())
    return "{\n" + ",\n".join([*lines, '  "models": {\n' + models + "\n  }"]) + "\n}\n"


def main():
    if len(sys.argv) > 1:
        raw = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    else:
        with urllib.request.urlopen(pricing.LITELLM_PRICES, timeout=60) as r:
            raw = json.load(r)
    old, new = json.loads(OUT.read_text())["models"], build(raw)
    for name in sorted(old.keys() | new["models"].keys()):
        a, b = old.get(name), new["models"].get(name)
        if a and b and not same(a, b):
            print(f"changed  {name}: {a['input']}/{a['output']} -> {b['input']}/{b['output']}")
        elif not b:
            print(f"removed  {name}")
    OUT.write_text(write(new))
    print(f"{len(new['models'])} models, {len(new['models'].keys() - old.keys())} new")


if __name__ == "__main__":
    main()
