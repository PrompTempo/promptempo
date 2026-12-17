"""Send your public profile to a leaderboard, take it down again, and the words to share it with.

Nothing here runs on its own. `auto()` only refreshes a profile you already published yourself, and
only when share.auto_publish is on.
"""
from __future__ import annotations

import time
import urllib.parse

from .. import accounts, brand
from ..analysis import insights
from ..analysis.periods import FIRST_DAY
from ..cloud.client import CloudError, call, site_name
from ..config import Config
from ..text import compact, money
from . import check, profile

AUTO_EVERY = 20 * 3600


def endpoint(cfg: Config) -> str:
    url = cfg.get("share.endpoint")
    if not url:
        raise CloudError("sign in first with `pt login`")
    return url


def parts(doc: dict) -> list[str]:
    """What kinds of things a profile holds, so a later one can be checked against what you agreed to."""
    return sorted([k for k, v in doc.items() if k not in ("signature", "to") and v is not None] + [f"windows.{k}" for k in doc["windows"]["all"]])


SHOWN = (("tools", "share per AI tool"), ("models", "share per model"), ("print", "hours and weekdays you prompt"),
         ("months", "totals per month"), ("calendar", "26-week activity calendar"))


def preview(con, cfg: Config, handle: str | None = None, crew: str | None = None, real_name=False) -> dict:
    """What publishing would show, for a person to look at first. `parts` goes back as `agreed`."""
    cfg.allow("publish")
    doc = profile.body(con, cfg, handle, crew, real_name)
    w = doc["windows"]["all"]
    return {"handle": doc["handle"], "crew": doc["crew"], "site": endpoint(cfg), "type": doc["type"], "level": doc["level"],
            "cost": w.get("cost"), "tokens": w["tokens"], "prompts": w["prompts"], "also": [text for k, text in SHOWN if k in doc],
            "left_out": [r["label"] for r in accounts.overview(con, cfg) if not r["share"]], "parts": parts(doc)}


def publish(con, cfg: Config, handle: str | None = None, crew: str | None = None, real_name=False, agreed: list | None = None) -> dict:
    """Sign and send. Remembers the handle and crew that worked. crew '' leaves the current crew. With `agreed`,
    refuses to send a kind of data that isn't in it."""
    cfg.allow("publish")
    url = endpoint(cfg)
    doc = profile.build(con, cfg, site_name(url), handle, crew, real_name)
    check.document(doc, time.time())
    new = [p for p in parts(doc) if agreed is not None and p not in agreed]
    if new:
        raise CloudError(f"nothing sent: your profile would now also hold {', '.join(new)}. Look at it and agree with `pt publish`")
    r = call(url, "/profiles", doc)
    if not str(r.get("url")).startswith(url + "/"):         # it's opened and posted later, so it has to be on that site
        r["url"] = f"{url}/@{doc['handle']}"
    cfg.set("share.handle", doc["handle"])
    cfg.set("share.crew", doc["crew"])
    if real_name:
        cfg.set("share.real_name_ok", [n for n in (doc["handle"], doc["crew"]) if n])
    cfg.set("share.agreed", sorted({*(agreed or []), *parts(doc)}))
    cfg.set("share.published", {"url": r["url"], "handle": doc["handle"], "endpoint": url, "at": time.time(),
                                "rank": r.get("rank"), "of": r.get("of")})
    cfg.save()
    return r


def unpublish(cfg: Config) -> dict:
    was = cfg.get("share.published") or {}
    url, handle = was.get("endpoint") or endpoint(cfg), was.get("handle") or cfg.get("share.handle")
    cfg.allow("unpublish")
    r = call(url, "/profiles/delete", profile.build_delete(site_name(url), handle))
    cfg.set("share.published", None)
    cfg.set("share.auto_publish", False)
    cfg.save()
    return {**r, "handle": handle}


def auto(con, cfg: Config) -> dict | None:
    was = cfg.get("share.published")
    if not cfg.get("share.auto_publish") or not was or was.get("endpoint") != cfg.get("share.endpoint"):
        return None
    if time.time() - was.get("at", 0) < AUTO_EVERY:
        return None
    return publish(con, cfg, agreed=cfg.get("share.agreed") or [])


def kit(con, cfg: Config, start: str = FIRST_DAY, end: str | None = None, label: str = "All time") -> dict:
    """Ready-to-post text and the links that open each network with it filled in."""
    cfg.allow("cards")
    ins = insights.cached(accounts.scoped(con, cfg), cfg, start, end)
    p, st, who = ins["period"], ins["streak"], ins["persona"]
    cost = cfg.get("share.include.cost", True) and p["cost"] >= 1
    facts = ([f"{money(p['cost'])} at API prices"] if cost else [f"{compact(p['tokens'])} tokens"]) + [
        f"{p['prompts']:,} prompts", f"{compact(p['tool_calls'])} tool calls"]
    if cost:
        facts.append(f"level {ins['level']['n']} {ins['level']['rank']}")
    if st["current"] >= 3:
        facts.append(f"{st['current']}-day streak")
    title = f"My AI coding type is {who['name']} ({who['code']})" if who else f"My AI coding stats, from {brand.DISPLAY}"
    lines = [f"{title}. {who['line']}" if who else title, "", f"{label}: " + ", ".join(facts)]
    solo = next((r["value"] for r in ins["records"] if r["id"] == "solo"), 0)
    if solo >= 1:
        lines.append(f"Longest my agents ran without me: {solo:.1f} hours")
    url = (cfg.get("share.published") or {}).get("url")
    lines += ["", f"What's yours? {url}" if url else "What's yours?"]
    text = "\n".join(lines)
    t = urllib.parse.quote(text)
    return {"text": text, "url": url, "links": {
        "x": f"https://x.com/intent/post?text={t}",
        "bluesky": f"https://bsky.app/intent/compose?text={t}",
        "threads": f"https://www.threads.net/intent/post?text={t}",
        "linkedin": f"https://www.linkedin.com/feed/?shareActive=true&text={t}",
        "reddit": f"https://www.reddit.com/submit?title={urllib.parse.quote(title)}&text={t}",
        "whatsapp": f"https://wa.me/?text={t}",
    }}
