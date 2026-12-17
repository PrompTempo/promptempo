"""Signed stat cards: a compact, shareable summary of a period, signed with the device key.

It's a file on your computer and sent nowhere. It holds totals, streaks, the busiest hour and your handle, and tools and
models unless `share.include` leaves them out. Never titles, projects, paths, accounts or this computer's name: it's built
from accounts.scoped(). The days themselves are only in it if you ask; otherwise there's a hash of them.
"""
from __future__ import annotations

import datetime as dt

from .. import __version__, accounts, brand
from ..analysis.periods import period, resolve_range
from ..config import Config
from . import keys

CARD_KIND = f"{brand.NAME}.card"


def build(con, cfg: Config, rng: str | None = "30d", start: str | None = None, end: str | None = None,
          include: dict | None = None, tools: list[str] | None = None) -> dict:
    cfg.allow("cards")
    s, e, label = resolve_range(rng, start, end)
    inc = {**(cfg.get("share.include") or {}), **(include or {})}
    con = accounts.scoped(con, cfg)
    p = period(con, s, e, tools)
    stats = {k: p[k] for k in ("cost", "responses", "prompts", "replies", "tool_calls", "sessions", "tokens", "cache_hit_rate",
                               "active_days", "days_in_range", "longest_streak", "peak_day", "busiest_hour", "daily_digest")}
    if inc.get("tools", True):
        stats["tools"] = p["tools"]
    if inc.get("models", True):
        stats["models"] = p["models"][:8]
    if inc.get("daily"):
        stats["daily"] = p["daily"]
    adapters = [r[0] for r in con.execute("SELECT DISTINCT tool FROM sessions")]
    card = {
        "kind": CARD_KIND, "v": 1,
        "issued": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "period": {"from": s, "to": e, "label": label},
        "subject": {"handle": cfg.get("share.handle")},
        "stats": stats,
        "pricing": "API-equivalent list prices",
        "collector": {"app": brand.NAME, "version": __version__, "sources": sorted(adapters)},
    }
    return keys.sign(card)


def verify(card: dict) -> dict:
    ok, fp, reason = keys.verify(card)
    if ok and card.get("kind") != CARD_KIND:
        ok, reason = False, f"not a {brand.DISPLAY} stat card"
    return {"valid": ok, "key": fp, "reason": reason}
