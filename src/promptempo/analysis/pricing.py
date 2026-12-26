"""Model prices: a bundled list, merged with price lists fetched from configurable HTTPS endpoints,
then the user's own overrides. Costs are always recomputed from stored token counts, so changing a
price fixes history too.

Endpoint formats:
  promptempo  {"models": {"id": {"input", "output", "cache_read", ...}}, "aliases": {...}} ($ per million tokens)
  litellm    LiteLLM's model_prices_and_context_window.json ($ per token, provider-prefixed keys)

Two things make one model cost different amounts, and both are optional in a list:
  long_context  [{"threshold", "input", "output", "cache_read"}] for requests with more input than that
  cache_write   when writing to the cache doesn't cost 1.25 times the input (cache_write_1h: 2 times)
  until         [{"before": "2027-01-01", "input", "output", "cache_read"}] for usage before that day, so a
                new price never changes what older usage cost

The bundled list is made by scripts/build_prices.py.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import re
import time
from importlib import resources
from pathlib import Path

from .. import net, paths
from ..config import LITELLM_PRICES, Config
from ..db import h64
from ..text import plain


def bundled() -> dict:
    return json.loads(resources.files("promptempo").joinpath("data/prices.json").read_text(encoding="utf-8"))


# Who makes a model, by how its name starts: their own price counts, not a reseller's.
MAKERS = {"claude": "anthropic", "gpt": "openai", "o1": "openai", "o3": "openai", "o4": "openai", "codex": "openai", "gemini": "gemini", "gemma": "gemini",
          "grok": "xai", "mistral": "mistral", "ministral": "mistral", "devstral": "mistral", "codestral": "mistral", "magistral": "mistral",
          "deepseek": "deepseek", "kimi": "moonshot", "glm": "zai", "qwen": "dashscope", "qwq": "dashscope", "minimax": "minimax", "mimo": "xiaomi_mimo",
          "command": "cohere_chat", "muse": "meta", "mercury": "inception", "swe": "cognition", "nova": "amazon_nova", "doubao": "volcengine",
          "mai": "github_copilot"}
FIELDS = {"input": "input_cost_per_token", "output": "output_cost_per_token", "cache_read": "cache_read_input_token_cost"}
WRITES = {"cache_write": "cache_creation_input_token_cost", "cache_write_1h": "cache_creation_input_token_cost_above_1hr"}
USUAL = {"cache_write": 1.25, "cache_write_1h": 2.0}        # times the input price; only other prices are kept
NEXT_VERSION = re.compile(r"\d|(?!-\d\d-\d\d(?!\d))[-.]\d{1,2}(?!\d)")
ABOVE = re.compile(r"input_cost_per_token_above_(\d+)k_tokens")


def maker(model: str) -> str | None:
    return next((p for name, p in MAKERS.items() if re.match(rf"{name}(?![a-z])", model)), None)


def _million(v: dict, suffix: str = "") -> dict:
    out = {k: round(v[f + suffix] * 1e6, 6) for k, f in (FIELDS | WRITES).items() if isinstance(v.get(f + suffix), (int, float))}
    out |= {k: out["input"] for k in WRITES if out.get(k) == 0 and "input" in out}     # 0 means no surcharge: the tokens are still input
    return {k: x for k, x in out.items() if k not in USUAL or ("input" in out and abs(x - USUAL[k] * out["input"]) > 0.01 * out["input"])}


def _litellm_entry(v: dict) -> dict | None:
    """One model's prices per million tokens, with the steps for long requests."""
    if steps := v.get("tiered_pricing"):
        first, *rest = [{"threshold": int(s["range"][0]), **_million(s)} for s in steps if s.get("range")] or [{}]
        entry, long = {k: x for k, x in first.items() if k != "threshold"}, rest
    else:
        entry = _million(v)
        long = [{"threshold": int(m[1]) * 1000, **_million(v, f"_above_{m[1]}k_tokens")} for k in v if (m := ABOVE.fullmatch(k))]
    if "input" not in entry or "output" not in entry:
        return None
    return {**entry, **({"long_context": sorted(long, key=lambda s: s["threshold"])} if long else {})}


def from_litellm(raw: dict) -> dict:
    """LiteLLM per-token prices -> promptempo per-million format.
    When a model is listed by several providers, its maker's price wins over resellers'."""
    models: dict = {}
    rank: dict = {}
    for key, v in raw.items():
        if not isinstance(v, dict) or key == "sample_spec":
            continue
        try:
            entry = _litellm_entry(v)
        except (TypeError, ValueError, KeyError, IndexError, AttributeError, OverflowError):
            continue
        if entry is None:
            continue
        mid, prov = key.split("/")[-1].lower(), str(v.get("litellm_provider") or "").lower()
        score = (0 if prov and prov == maker(mid) else 1, 1 if "/" in key else 0)
        if mid not in rank or score < rank[mid]:
            models[mid], rank[mid] = {**entry, "provider": prov or None}, score
    return {"models": models, "aliases": {}}


NUMBERS = (*FIELDS, *WRITES)


def _rates(v) -> dict | None:
    """The prices in an entry, or None if one of them isn't a sane number."""
    if not isinstance(v, dict):
        return None
    out = {k: v[k] for k in NUMBERS if v.get(k) is not None}
    ok = all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x < 1e6 for x in out.values())      # NaN fails too
    return out if ok else None


def _is_size(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e12


def _is_day(v) -> bool:
    try:
        return dt.date.fromisoformat(v).isoformat() == v
    except (TypeError, ValueError):
        return False


def _entry(v) -> dict | None:
    """One model of a list, with only the fields we know, or None if it's malformed."""
    out = _rates(v)
    if not out:
        return None
    if isinstance(v.get("provider"), str):
        out["provider"] = plain(v["provider"])[:40]
    long, until = v.get("long_context") or [], v.get("until") or []
    for field, rows, at, ok in (("long_context", [long] if isinstance(long, dict) else long, "threshold", _is_size), ("until", until, "before", _is_day)):
        if not isinstance(rows, list):
            return None
        parts = [(_rates(r), r.get(at) if isinstance(r, dict) else None) for r in rows]
        if any(not rates or not ok(where) for rates, where in parts):
            return None
        if parts:
            out[field] = [{at: where, **rates} for rates, where in parts]
    return out


def checked(raw) -> dict:
    """A price list from outside with only what's usable: a malformed entry is left out, not the whole list."""
    raw = raw if isinstance(raw, dict) else {}
    models, aliases = (raw.get(k) if isinstance(raw.get(k), dict) else {} for k in ("models", "aliases"))
    entries = {k.lower(): _entry(v) for k, v in models.items() if len(k) <= 200}
    return {"models": {k: v for k, v in entries.items() if v},
            "aliases": {k.lower(): v.lower() for k, v in aliases.items() if isinstance(v, str) and 0 < len(k) <= 200}}


def _cache_file(name: str) -> Path:
    """Endpoint names come from settings, so one that isn't a plain file name gets a made-up one."""
    safe = name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,60}", name) else f"list-{h64('prices', name) & 0xFFFFFFFF:08x}"
    return paths.data_dir() / "price-cache" / f"{safe}.json"


def _load(name: str) -> dict | None:
    try:
        kept = json.loads(_cache_file(name).read_text(encoding="utf-8"))
        return {**kept, "fetched_at": float(kept["fetched_at"]), "prices": checked(kept["prices"])}
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return None


def _save(name: str, prices: dict, url: str | None = None, etag: str | None = None) -> None:
    paths.write_private(_cache_file(name), json.dumps({"fetched_at": time.time(), "etag": etag, "url": url, "prices": prices}))


def fetch_endpoint(ep: dict, force: bool = False, max_age_h: float = 24, timeout: float = 10) -> tuple[dict | None, str]:
    """Return (price list in promptempo format, status). Uses the on-disk copy when fresh or offline."""
    name, url = str(ep.get("name") or "endpoint"), ep.get("url")
    kept = _load(name)
    old = kept and kept["prices"]
    if kept and not force and time.time() - kept["fetched_at"] < max_age_h * 3600:
        return old, f"cached {int((time.time() - kept['fetched_at']) / 3600)}h ago"
    if not url:                             # offline, or a list that was imported by hand
        return old, f"from {time.strftime('%Y-%m-%d', time.localtime(kept['fetched_at']))}" if kept else "not downloaded"
    again = " (using cache)" if kept else ""
    try:
        etag = kept and not force and kept.get("etag")
        got = net.fetch(url, headers={"If-None-Match": etag} if isinstance(etag, str) else None, timeout=timeout)
        if got.status == 304 and kept:
            _save(name, old, url, etag)
            return old, "not modified"
        if got.status != 200:
            return old, f"HTTP {got.status}{again}"
        raw = json.loads(got.body)
        prices = checked(from_litellm(raw) if ep.get("format") == "litellm" else raw)
        if not prices["models"]:
            return old, f"holds no prices{again}"
        _save(name, prices, url, got.headers.get("ETag"))
        return prices, f"fetched {len(prices['models'])} models"
    except net.NetError as e:
        return old, f"offline: {e}{again}"
    except (OSError, ValueError, RecursionError) as e:
        return old, f"unreadable: {type(e).__name__}{again}"


IMPORTED = {"name": "imported", "url": None, "format": "promptempo", "enabled": True}


def import_file(cfg: Config, path) -> tuple[str, int]:
    """Use a price list somebody downloaded. LiteLLM's public file stands in for the fetched copy; a list in our
    own format becomes a source of its own. Returns (which source, how many models)."""
    try:
        raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"can't read {path}: {e.strerror}") from None
    except (ValueError, RecursionError):
        raise ValueError(f"{path} isn't JSON") from None
    ours = isinstance(raw, dict) and isinstance(raw.get("models"), dict)
    prices = checked(raw if ours else from_litellm(raw) if isinstance(raw, dict) else None)
    if not prices["models"]:
        raise ValueError(f"{path} has no price that's a number" if ours and raw["models"] else f"{path} holds no prices in a format Promptempo knows")
    eps = list(cfg.get("pricing.endpoints") or [])
    name = IMPORTED["name"] if ours else next((e["name"] for e in eps if e.get("url") == LITELLM_PRICES and e.get("name")), "litellm")
    if ours and not any(e.get("name") == name for e in eps):
        cfg.set("pricing.endpoints", eps + [IMPORTED])
        cfg.save()
    _save(name, prices)
    return name, len(prices["models"])


def steps(price: dict) -> list[dict]:
    """The steps for long requests, smallest first. A list may also hold a single one."""
    long = price.get("long_context") or []
    return sorted((s for s in ([long] if isinstance(long, dict) else long) if s.get("threshold")), key=lambda s: s["threshold"])


class Pricer:
    """Resolve a model id to a price and compute cost parts (input, output, cache read, cache write)."""

    def __init__(self, cfg: Config, refresh: bool | None = None, force: bool = False):
        b = bundled()
        self.rules = b.get("rules", {})
        self.layers: list[tuple[str, dict]] = [("bundled", b)]
        self.status: dict[str, str] = {}
        max_age = cfg.get("pricing.refresh_hours", 24)
        try:
            cfg.allow("prices")
        except ValueError:                      # offline: use what was fetched before, and never ask again
            refresh, force = False, False
            online = False
        else:
            online = True
        for ep in cfg.get("pricing.endpoints", []) or []:
            if not ep.get("enabled", True):
                continue
            prices, status = fetch_endpoint(ep if online else {**ep, "url": None}, force=force, max_age_h=max_age if refresh is not False else 1e9)
            self.status[ep.get("name") or ep.get("url")] = status
            if prices:
                self.layers.append((ep.get("name") or "endpoint", prices))
        self.layers.append(("override", checked({"models": cfg.get("pricing.overrides"), "aliases": cfg.get("pricing.aliases")})))
        # merged view: later layers win
        self.models: dict[str, dict] = {}
        self.source: dict[str, str] = {}
        self.aliases: dict[str, str] = {}
        own = {"override": True} | {e.get("name") or "endpoint": e.get("format", "promptempo") != "litellm" for e in cfg.get("pricing.endpoints", []) or []}
        for name, layer in self.layers:
            for k, v in layer["models"].items():
                # field-wise: a later source updates the fields it has and keeps the rest (e.g. cache_read)
                have = self.models.get(k, {})
                if own.get(name) and ("input" in v or "output" in v):       # a price somebody set themselves holds for every day and size
                    have = {f: x for f, x in have.items() if f not in ("until", "long_context", *WRITES)}
                self.models[k] = {**have, **v}
                self.source[k] = name
            self.aliases.update(layer["aliases"])
        self._keys = sorted(self.models, key=len, reverse=True)
        self._alias_keys = sorted(self.aliases, key=len, reverse=True)
        self._cache: dict[str, tuple[str | None, str | None]] = {}

    def resolve(self, model: str | None) -> tuple[str | None, str | None]:
        """model id -> (price key, how) with how in exact | alias | prefix."""
        m = (model or "").lower()
        if m in self._cache:
            return self._cache[m]
        res: tuple[str | None, str | None] = (None, None)
        # names differ by tool: "anthropic/claude-opus-5-5", "us.anthropic.claude-opus-5-5-v1:0" on Bedrock, "claude-opus-5.5" in Copilot
        cand = [m, re.sub(r"^.*(/|anthropic\.)", "", m), m.split("@")[0]]
        cand.append(cand[1].replace(".", "-"))
        for c in cand:
            if c in self.models:
                res = (c, "exact")
                break
        else:
            for a in self._alias_keys:
                if m.startswith(a) and self.aliases[a] in self.models:
                    res = (self.aliases[a], "alias")
                    break
            else:
                for base in (cand[1], cand[3]):
                    k = next((k for k in self._keys if base.startswith(k) and not NEXT_VERSION.match(base[len(k):])), None)
                    if k:
                        res = (k, "prefix")
                        break
        self._cache[m] = res
        return res

    def price(self, key: str, size: int = 0, ts: float | None = None) -> dict:
        """What a model cost on that day (today if not given), for a request with `size` tokens of input."""
        p = self.models[key]
        if p.get("until"):
            day = (dt.datetime.fromtimestamp(ts, dt.timezone.utc) if ts else dt.datetime.now(dt.timezone.utc)).date().isoformat()
            p = next((u for u in sorted(p["until"], key=lambda u: u["before"]) if day < u["before"]), p)
        for step in steps(p):
            if size > step["threshold"]:
                p = {**p, **step}
        return p

    def cost(self, model, inp, out, cr, cw5, cw1, speed=None, ts=None):
        """-> ((c_in, c_out, c_cache_read, c_cache_write), priced_as) or (None, None) if unknown."""
        key, how = self.resolve(model)
        if not key:
            return None, None
        p = self.price(key, 0 if speed == "sum" else inp + cr + cw5 + cw1, ts)      # a sum of many requests isn't one long one
        i, o = float(p.get("input", 0)), float(p.get("output", 0))
        r = float(p["cache_read"]) if p.get("cache_read") is not None else i * 0.1
        mult = self.rules.get("fast", 2.0) if speed == "fast" else 1.0
        w5 = p.get("cache_write", i * self.rules.get("cache_write_5m", 1.25))
        w1 = p.get("cache_write_1h", i * self.rules.get("cache_write_1h", 2.0))
        parts = (mult * inp * i / 1e6, mult * out * o / 1e6, mult * cr * r / 1e6, mult * (cw5 * w5 + cw1 * w1) / 1e6)
        label = key if how == "exact" else f"{key} ({how})"
        return parts, f"{label} · {self.source.get(key, '?')}"


def public_pricer(cfg: Config) -> Pricer:
    """Knows only published models: the bundled list and the cached public one, not your overrides,
    aliases or private endpoints. Never goes online."""
    on = [e for e in cfg.get("pricing.endpoints", []) or [] if e.get("url") == LITELLM_PRICES and _cache_file(e.get("name") or "endpoint").exists()]
    view = {"pricing.endpoints": on}
    return Pricer(type("Public", (), {"get": staticmethod(lambda k, d=None: view.get(k, d)), "allow": staticmethod(cfg.allow)})(), refresh=False)


def recompute(con, pricer: Pricer) -> collections.Counter:
    """Price every stored response again, and write the ones that changed. Returns how many had no price, by model."""
    changed, unpriced = [], collections.Counter()
    for h, model, inp, out, cr, cw5, cw1, speed, ext, ts, *have in con.execute(
            "SELECT h, model, inp, out, cread, cw5, cw1, speed, ext_cost, ts, cost, c_in, c_out, c_cr, c_cw, priced FROM usage"):
        parts, how = pricer.cost(model, inp, out, cr, cw5, cw1, speed, ts)
        if parts:
            new = [sum(parts), *parts, how]
        elif ext:
            new = [ext, 0, 0, 0, 0, "reported by the tool"]         # the tool's own figure, not split by kind of token
        else:
            new = [0, 0, 0, 0, 0, None]
            unpriced[model] += 1
        if new != have:
            changed.append((*new, h))
    con.executemany("UPDATE usage SET cost=?, c_in=?, c_out=?, c_cr=?, c_cw=?, priced=? WHERE h=?", changed)
    con.commit()
    return unpriced
