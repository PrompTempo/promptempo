"""What the dashboard can ask for: docs/data-contract.md, "Live API". One function per address.

A GET changes nothing and sends nothing. Each function gets the state and the query or body, and returns
something to send as JSON, or a PNG.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import threading
import webbrowser

from .. import accounts, core, db, privacy
from ..analysis import insights
from ..analysis.periods import resolve_range
from ..cloud import client as cloud
from ..config import DEFAULTS, Config
from ..setup import updates
from ..share import poster, publish
from ..share.public import LooksPersonal


class State:
    """What the requests of one `pt ui` share."""

    def __init__(self, cfg: Config, token: str):
        self.cfg, self.token = cfg, token
        self.lock, self.installing = threading.Lock(), threading.Lock()
        self._payload: dict | None = None
        self.login: dict = {"state": "none"}
        self.update: dict | None = None         # what the last look for a newer version found

    def payload(self) -> dict:
        with self.lock:
            if self._payload is None:
                self._payload = core.payload(self.cfg)
            return self._payload

    def changed(self) -> None:
        with self.lock:
            self._payload = None
            self.cfg = Config(self.cfg.path)

    def look_again(self) -> None:
        """Before each request: settings can also be changed in a terminal while this runs, like with `pt offline`."""
        try:
            now = Config(self.cfg.path)
        except SystemExit as e:             # somebody is editing the file
            raise ValueError(str(e)) from None
        with self.lock:
            if now.get("privacy.offline") != self.cfg.get("privacy.offline"):
                self.update = None
            if now.data != self.cfg.data:
                self.cfg, self._payload = now, None

    def sign_in(self, server: str) -> dict:
        """Start signing in and come back once there's a code to show. The browser tab does the rest."""
        me = self.login = {"state": "starting"}
        shown = threading.Event()

        def show(code, link):
            me.update(state="waiting", code=code, link=link)
            shown.set()
            webbrowser.open_new_tab(link)

        def work():
            try:
                r = cloud.login(Config(self.cfg.path), server, on_code=show)
                self.changed()
                me.update(state="done", approved=r.get("approved", True), device=r.get("code"))
            except ValueError as e:
                me.update(state="failed", error=str(e))
            except Exception as e:
                me.update(state="failed", error=f"{type(e).__name__}: {e}")
            shown.set()
        threading.Thread(target=work, daemon=True).start()
        shown.wait(25)
        return me


def _database():
    return contextlib.closing(db.connect())


def _day(v: str | None, what: str) -> str:
    try:
        return dt.date.fromisoformat(v or "").isoformat()
    except ValueError:
        raise ValueError(f"{what} must be a date like 2026-01-31") from None


# ---- looking -----------------------------------------------------------------------------------

def _data(state: State, q: dict) -> dict:
    return state.payload()


def _insights(state: State, q: dict) -> dict:
    start, end = _day(q.get("from"), "from"), _day(q.get("to"), "to")
    if start > end:
        raise ValueError("from is after to")
    with _database() as con:
        return insights.cached(con, state.cfg, start, end)


def _templates(state: State, q: dict) -> list[dict]:
    return poster.templates()


def _poster(state: State, q: dict) -> bytes:
    with _database() as con:
        tools = [t for t in q.get("tools", "").split(",") if t] or None
        return poster.render(con, state.cfg, q.get("template", "summary"), q.get("range") or None, q.get("from"), q.get("to"),
                             q.get("theme", "dark"), tools, q.get("handle") or None)


def _kit(state: State, q: dict) -> dict:
    start, end, label = resolve_range(q.get("range") or "all", q.get("from"), q.get("to"))
    with _database() as con:
        return publish.kit(con, state.cfg, start, end, label)


def _publish_preview(state: State, q: dict) -> dict:
    with _database() as con:
        try:
            return publish.preview(con, state.cfg, q.get("handle") or None, q.get("crew"), q.get("real_name") == "1")
        except LooksPersonal as e:
            return {"personal": str(e).split(". Pick")[0]}


def _login_state(state: State, q: dict) -> dict:
    return state.login


def _account(state: State, q: dict) -> dict:
    return cloud.status(state.cfg)


def _update_state(state: State, q: dict) -> dict:
    return state.update or updates.status(state.cfg)


# ---- doing ---------------------------------------------------------------------------------------

def _collect(state: State, body: dict) -> dict:
    r = core.collect(state.cfg)
    state.changed()
    return r


def _switch(state: State, body: dict) -> dict:
    """The page can turn the privacy and sharing switches on and off, and no other setting."""
    key, value = body.get("key"), body.get("value")
    group, _, name = key.rpartition(".") if isinstance(key, str) else ("", "", "")
    switches = {"privacy": DEFAULTS["privacy"], "share.include": DEFAULTS["share"]["include"]}.get(group, {})
    if not isinstance(switches.get(name), bool):
        raise ValueError(f"unknown setting {key!r}")
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be true or false")
    cfg, scrubbed = Config(state.cfg.path), {}
    cfg.set(key, value)
    cfg.save()
    if group == "privacy":
        with _database() as con:
            scrubbed = privacy.scrub(con, cfg)
        state.update = None             # being online or not changes what there is to say
    state.changed()
    return {"ok": True, "config": cfg.data, "scrubbed": scrubbed}


def _change_account(state: State, body: dict) -> dict:
    """Rename an account, set its plan price, or choose where it counts."""
    cfg = Config(state.cfg.path)
    with _database() as con:
        change = _account_change(body, {a["id"] for a in accounts.overview(con, cfg)})
        accounts.update(cfg, body["id"], **change)
        cfg.save()
        rows = accounts.overview(con, cfg)
    state.changed()
    return {"ok": True, "accounts": rows}


def _account_change(body: dict, known: set[str]) -> dict:
    if not isinstance(body.get("id"), str) or body["id"] not in known:
        raise ValueError("no such account")
    extra = set(body) - {"id", "name", "plan_usd_month", "share", "sync"}
    if extra or len(body) < 2:
        raise ValueError(f"can't change {', '.join(sorted(extra))}" if extra else "nothing to change")
    change = {k: v for k, v in body.items() if k != "id"}
    if "name" in change:
        name = change["name"]
        if name is not None and (not isinstance(name, str) or len(name.strip()) > 40):
            raise ValueError("a name is up to 40 characters")
        change["name"] = (name or "").strip() or None
    if "plan_usd_month" in change:
        plan = change["plan_usd_month"]
        if plan is not None and (isinstance(plan, bool) or not isinstance(plan, (int, float)) or not 0 <= plan <= 100_000):
            raise ValueError("a plan price is dollars per month, like 100")
        change["plan_usd_month"] = plan or None
    for k in ("share", "sync"):
        if not isinstance(change.get(k, True), bool):
            raise ValueError(f"{k} must be true or false")
    return change


def _login(state: State, body: dict) -> dict:
    server = str(body.get("server") or "").strip() or cloud.site(state.cfg)
    if not server:
        raise ValueError("there's no public site yet, so give the address of yours")
    state.cfg.allow("login")
    return state.sign_in(server)


def _publish(state: State, body: dict) -> dict:
    agreed = body.get("agreed")             # the `parts` of the preview the person said yes to
    if not agreed or not isinstance(agreed, list):
        raise ValueError("look at what would be public first")
    with _database() as con:
        r = publish.publish(con, state.cfg, body.get("handle") or None, body.get("crew"), body.get("real_name") is True, agreed)
    state.changed()
    return r


def _unpublish(state: State, body: dict) -> dict:
    r = publish.unpublish(state.cfg)
    state.changed()
    return r


def _sync(state: State, body: dict) -> dict:
    return cloud.sync(state.cfg, dry_run=body.get("dry_run") is not False)


def _update_check(state: State, body: dict) -> dict:
    state.update = updates.check(state.cfg)
    return state.update


def _update_install(state: State, body: dict) -> dict:
    """Install the version the last look found. The page can't name a package or a version."""
    if body:
        raise ValueError("this only installs the version that was just found")
    if not state.installing.acquire(blocking=False):
        raise ValueError("an update is already being installed")
    try:
        found = state.update or {}
        if found.get("state") != "newer" or not found.get("can_install"):
            raise ValueError("check for updates first")
        state.cfg.allow("updates")
        updates.install(found["newest"], capture=True)
        state.update = {**found, "state": "installed", "text": f"{found['newest']} is installed. Stop pt ui and start it again to use it"}
        return state.update
    finally:
        state.installing.release()


GET = {"/api/data": _data, "/api/insights": _insights, "/api/poster": _poster, "/api/poster/templates": _templates, "/api/share/kit": _kit,
       "/api/publish": _publish_preview, "/api/login": _login_state, "/api/account": _account, "/api/update": _update_state}
POST = {"/api/collect": _collect, "/api/config": _switch, "/api/accounts": _change_account, "/api/login": _login, "/api/publish": _publish,
        "/api/unpublish": _unpublish, "/api/sync": _sync, "/api/update": _update_check, "/api/update/install": _update_install}
