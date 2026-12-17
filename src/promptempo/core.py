"""Operations shared by every interface (CLI, TUI, web server)."""
from __future__ import annotations

import datetime as dt

from . import db, privacy
from .analysis import insights, personas, pricing, report
from .collect import all_adapters
from .collect.engine import Collector
from .config import Config


def detect(cfg: Config):
    disabled = set(cfg.get("sources.disabled", []) or [])
    out = []
    for a in all_adapters():
        d = a.detect(cfg)
        d.note = "disabled in config" if a.id in disabled else d.note
        out.append(d)
    return out


def collect(cfg: Config, only: set[str] | None = None, refresh_prices: bool | None = None, progress=None) -> dict:
    """Read changed files from every enabled tool, reprice everything, record the run. Returns the run summary."""
    con = db.connect()
    try:
        col = Collector(con, cfg)
        col.collect(all_adapters(), only=only, progress=progress)
        pricer = pricing.Pricer(cfg, refresh=refresh_prices)
        unpriced = pricing.recompute(con, pricer)
        privacy.forget_old(con, cfg)
        summary = col.finish(unpriced)
        summary["price_status"] = pricer.status
        prev = con.execute("SELECT id, started FROM runs WHERE finished IS NOT NULL AND id<? ORDER BY id DESC LIMIT 1",
                           (col.run,)).fetchone()
        summary["previous_run"] = {"id": prev[0], "started": prev[1]} if prev else None
        return summary
    finally:
        con.close()


def payload(cfg: Config, with_sources: bool = True) -> dict:
    con = db.connect()
    try:
        pricer = pricing.Pricer(cfg, refresh=False)
        unp: dict = {}
        for (m, n) in con.execute("SELECT model, count(*) FROM usage WHERE priced IS NULL GROUP BY model"):
            unp[m] = n
        out = report.build(con, cfg, pricer=pricer, unpriced=unp, detections=detect(cfg) if with_sources else None)
        since = (dt.date.today() - dt.timedelta(days=29)).isoformat()
        out["insights"] = {"all": insights.cached(con, cfg), "month": insights.cached(con, cfg, since)}
        out["types"] = personas.catalog()
        return out
    finally:
        con.close()
