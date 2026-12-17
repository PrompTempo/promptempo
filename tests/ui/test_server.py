"""The local dashboard server, seen by somebody who shouldn't be let in."""
import http.client
import json
import re
import socket
import threading
import time

import pytest

from promptempo import __version__, db
from promptempo.config import Config
from promptempo.setup import updates
from promptempo.ui import api as routes
from promptempo.ui import export, security, server


@pytest.mark.parametrize("path", [*routes.GET, *routes.POST])
def test_every_address_needs_the_token_and_the_right_host(api, path):
    body = {} if path in routes.POST else None
    assert api(path, body, token=None)[0] == api(path, body, token="wrong")[0] == api(path, body, token="t\u00e9st")[0] == 401
    for host in ("evil.example", f"evil.example:{api.port}", "127.0.0.1", f"127.0.0.1:{api.port + 1}", f"127.0.0.1.evil.example:{api.port}"):
        assert api(path, body, Host=host)[0] == 403         # a site that points its own name at this computer
    for origin in ("https://evil.example", "null", "", f"https://127.0.0.1:{api.port}"):
        if origin:
            assert api(path, body, Origin=origin)[0] == 403


def test_the_page_itself_is_let_in(api):
    for host in (f"127.0.0.1:{api.port}", f"localhost:{api.port}"):
        assert api("/api/account", Host=host, Origin=f"http://{host}")[0] == 200


def test_the_page_is_not_for_other_sites_either(api):
    assert api("/", token=None, Host="evil.example", raw=True)[0] == 403
    status, page, headers = api("/", token=None, raw=True)
    assert status == 200 and b"test-token" not in page
    assert headers["X-Frame-Options"] == "DENY" and headers["X-Content-Type-Options"] == "nosniff" and headers["Referrer-Policy"] == "no-referrer"
    assert headers["Cache-Control"] == "no-store" and headers["Cross-Origin-Resource-Policy"] == "same-origin" and not headers["Access-Control-Allow-Origin"]
    assert "Python" not in headers["Server"]


@pytest.mark.skipif(not export.web_built(), reason="web app not built")
def test_the_page_may_only_run_its_own_scripts(api):
    _, page, headers = api("/", token=None, raw=True)
    rules = dict(r.strip().split(" ", 1) for r in headers["Content-Security-Policy"].split(";"))
    assert rules["default-src"] == "'none'" and rules["connect-src"] == "'self'" and rules["frame-ancestors"] == "'none'"
    assert "unsafe" not in rules["script-src"]
    assert rules["form-action"].startswith("https: ") and "'unsafe" not in rules["form-action"]           # Share opens a comparison on the site
    assert rules["script-src"].count("sha256-") == len(re.findall(rb"<script>", page))


@pytest.mark.parametrize("path", ["/../../../config.json", "/%2e%2e/%2e%2e/config.json", "/assets/../../db.py", "/assets/app.js.map", "//config.json",
                                  "/fonts/../../../config.json", "/fonts/OFL.txt", "/fonts/%2e%2e/OFL.txt", "/index.html/../../__init__.py"])
def test_no_path_reaches_other_files(api, path):
    """Anything unknown is the page itself, or not there. http.client sends the path as it is."""
    con = http.client.HTTPConnection("127.0.0.1", api.port)
    con.request("GET", path)
    r = con.getresponse()
    body = r.read()
    con.close()
    assert r.status == 404 or body == api("/", raw=True)[1]


def test_the_files_it_does_serve(api):
    if export.web_built():
        assert api("/assets/app.js", raw=True)[2]["Content-Type"].startswith("text/javascript")
        assert api("/assets/app.css", raw=True)[2]["Content-Type"].startswith("text/css")
    assert api("/fonts/IBMPlexMono-Regular.ttf", raw=True)[2]["Content-Type"] == "font/ttf"
    assert api("/api/nothing")[0] == api("/api/nothing", {})[0] == 404
    assert api("/api/data", {})[0] == 404 and api("/api/collect")[0] == 404       # looking and doing are kept apart


@pytest.mark.parametrize("body", [b"{", b"[]", b"7", b"[" * 100_000, b"\xff\xfe", b'{"key": 1}'])
def test_bodies_that_make_no_sense(api, body):
    status, answer = api("/api/config", body)
    assert status == 400 and answer["error"]


def raw(port, *lines):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as s:
        s.sendall("\r\n".join([*lines, "", ""]).encode())
        return b"".join(iter(lambda: s.recv(4096), b"")).decode()       # the body can come after the headers


def test_a_body_that_never_ends(api):
    """It's refused by what it claims to be, without reading it."""
    head = ["POST /api/config HTTP/1.1", f"Host: 127.0.0.1:{api.port}", "X-PT-Token: test-token"]
    assert "request too large" in raw(api.port, *head, "Content-Length: 99999999999")
    for length in ("-1", "1e3", "\u0661"):
        assert " 400 " in raw(api.port, *head, f"Content-Length: {length}")
    assert " 400 " in raw(api.port, *head, "Transfer-Encoding: chunked")
    assert api("/api/account")[0] == 200


def test_a_silent_connection_is_dropped(api, monkeypatch):
    monkeypatch.setattr(server.Handler, "timeout", 0.3)
    with socket.create_connection(("127.0.0.1", api.port), timeout=10) as s:
        s.sendall(b"GET / HTTP/1.1\r\n")
        assert s.recv(100) == b""


def test_it_only_listens_to_this_computer(api, used):
    httpd, state = server.listen(used)
    try:
        assert httpd.server_address[0] == "127.0.0.1" and len(state.token) >= 32
        assert server.listen(used)[1].token != state.token
    finally:
        httpd.server_close()


@pytest.mark.parametrize("key, value", [
    ("share.endpoint", "https://evil.example"), ("account.server", "https://evil.example"), ("pricing.endpoints", []), ("sources.extra_roots", {}),
    ("privacy.store_titles", "no"), ("privacy.keep_names_days", 0), ("privacy", False), ("share.include", False), ("share.include.evil", True), ("privacy.__class__", True),
    ("share.auto_publish", True), ("sync.enabled", True), (None, True), (["privacy.offline"], False)])
def test_the_page_can_only_flip_known_switches(api, key, value):
    before = Config().data
    assert api("/api/config", {"key": key, "value": value})[0] == 400
    assert Config().data == before


def test_a_switch_also_removes_what_was_stored(api):
    assert any(s["project"] for s in api("/api/data")[1]["sessions"])
    status, got = api("/api/config", {"key": "privacy.store_projects", "value": False})
    assert status == 200 and got["scrubbed"]["projects"] == 1
    assert {s["project"][:8] for s in api("/api/data")[1]["sessions"]} == {"project-"}


def test_an_error_does_not_stop_the_server(api, monkeypatch):
    monkeypatch.setitem(routes.GET, "/api/account", lambda state, q: 1 / 0)
    assert api("/api/account") == (500, {"error": "ZeroDivisionError: division by zero"})
    assert api("/api/update")[0] == 200


def test_the_posters_and_the_collection(api):
    assert api("/api/poster?template=summary&range=7d&theme=light", raw=True)[1][:4] == b"\x89PNG"
    assert {t["id"] for t in api("/api/poster/templates")[1]} >= {"summary", "type"}
    for bad in ("template=nope", "range=nope", "from=x&to=y"):
        assert api("/api/poster?" + bad)[0] == 400
    assert api("/api/collect", {})[1]["new_usage"] == 0


# ---- updating from the page ------------------------------------------------------------------------------

@pytest.fixture
def newer(api, used, monkeypatch):
    """Online, released, and PyPI has 99.0. installed: what pip was asked for."""
    log = []
    used.set("privacy.offline", False)
    used.save()
    monkeypatch.setattr(updates, "released", lambda: True)
    monkeypatch.setattr(updates, "how", lambda: ("pip install --upgrade promptempo", True))
    monkeypatch.setattr(updates, "newer", lambda cfg: cfg.allow("updates") or "99.0")
    monkeypatch.setattr(updates, "install", lambda version, capture=False: log.append(version) or time.sleep(0.5))
    api.state.installed = log
    return api


def test_this_build_has_nothing_to_look_for(api):
    r = api("/api/update")[1]
    assert (r["state"] == "unreleased") is not updates.released() and r["version"] == __version__
    assert api("/api/update/install", {}) == (400, {"error": "check for updates first"})


def test_looking_then_installing(newer):
    assert newer("/api/update")[1]["state"] == "ready"              # opening the page asks nobody
    assert newer("/api/update/install", {})[0] == 400               # not before it was found and shown
    found = newer("/api/update", {})[1]
    assert (found["state"], found["newest"], found["can_install"]) == ("newer", "99.0", True)
    assert newer("/api/update")[1] == found                         # reloading the page remembers it
    for body in ({"version": "98.0"}, {"package": "evil"}, {"newest": "1"}):
        assert newer("/api/update/install", body)[0] == 400
    assert newer.state.installed == []
    assert newer("/api/update/install", {})[1]["state"] == "installed" and newer.state.installed == ["99.0"]
    assert newer("/api/update/install", {})[0] == 400               # once is enough


def test_one_install_at_a_time(newer):
    newer("/api/update", {})
    answers = []
    many = [threading.Thread(target=lambda: answers.append(newer("/api/update/install", {})[0])) for _ in range(4)]
    for t in many:
        t.start()
    for t in many:
        t.join()
    assert sorted(answers) == [200, 400, 400, 400] and newer.state.installed == ["99.0"]


def test_going_offline_in_between(newer):
    newer("/api/update", {})
    assert newer("/api/config", {"key": "privacy.offline", "value": True})[0] == 200
    assert newer("/api/update")[1]["state"] == "offline"
    assert newer("/api/update/install", {})[0] == 400 and newer("/api/update", {})[1]["state"] == "offline"
    assert newer.state.installed == []


def test_pip_failing_is_shown(newer, monkeypatch):
    def failing(version, capture=False):
        raise updates.UpdateError("pip failed (1), so Promptempo wasn't updated:\nno space left")
    monkeypatch.setattr(updates, "install", failing)
    newer("/api/update", {})
    status, r = newer("/api/update/install", {})
    assert status == 400 and "no space left" in r["error"] and newer("/api/update")[1]["state"] == "newer"


# ---- what an exported file gives away ----------------------------------------------------------------------

@pytest.mark.skipif(not export.web_built(), reason="web app not built")
def test_an_exported_file_keeps_secrets_out(used, home):
    from promptempo import core
    used.set("pricing.endpoints", [{"name": "ours", "url": "https://me:pass@prices.example/list.json?key=sekret#x", "format": "litellm", "enabled": False}])
    used.set("account", {"mode": "cloud", "server": "https://promptempo.acme.example", "org": {"id": "x", "name": "Acme Corp"}})
    used.set("share.handle", "ghostshift")
    used.set("share.endpoint", "https://promptempo.example")
    with db.connect() as con:
        con.execute("UPDATE sessions SET title='</script><script>alert(1)</script><!--'")
    page = export.html(core.payload(used))
    for secret in ("sekret", "pass@", "Acme", "acme.example", "promptempo.example", "ghostshift", str(home), "</script><script>alert", "test-token"):
        assert secret not in page, secret
    data = json.loads(re.search(r"window\.__PT_DATA__=(\{.*?\});window\.__PT_MODE__", page, re.S).group(1))
    assert data["sessions"][0]["title"].startswith("</script>") and data["pricing"]["endpoints"][0]["url"] == "https://prices.example/list.json"
    assert "Content-Security-Policy" in page.split("<script")[0] and security.EXPORT_RULES in page and "connect-src" not in security.EXPORT_RULES and "form-action 'none'" in security.EXPORT_RULES


def test_a_neighbours_folder_is_not_taken_for_home(monkeypatch, tmp_path):
    from promptempo import paths
    monkeypatch.setattr(paths, "HOME", tmp_path / "me")
    blank = {"pricing": {"endpoints": None}, "share": {"include": {}}}
    text = export._for_a_file({**blank, "a": [str(tmp_path / "me"), str(tmp_path / "me/x"), str(tmp_path / "meg/x")]})
    assert json.loads(text)["a"][0] == "~" and json.loads(text)["a"][2] == str(tmp_path / "meg/x") and json.loads(text)["a"][1].startswith("~")


def test_csv_can_not_carry_a_formula(used):
    con = db.connect()
    con.execute("UPDATE sessions SET title='=HYPERLINK(\"https://evil.example\")', project='@SUM(1)'")
    lines = export.table_csv(con, "sessions")
    assert "'=HYPERLINK" in lines and "'@SUM" in lines and ',"=' not in lines and ",@" not in lines
    for bad in ("nope", "usage; DROP TABLE usage", "sqlite_master", "auth"):
        with pytest.raises(ValueError, match="unknown table"):
            export.table_csv(con, bad)
    con.close()


def test_serve_opens_the_page_with_its_token(used, sealed_off, monkeypatch):
    ready = []
    monkeypatch.setattr(server.ThreadingHTTPServer, "serve_forever", lambda self: time.sleep(0.6))
    server.serve(used, on_ready=ready.append)
    assert sealed_off == ready and re.fullmatch(r"http://127\.0\.0\.1:\d+/\?token=[\w-]{32}", ready[0])


def test_settings_changed_in_a_terminal_count_at_once(api, used):
    assert api("/api/data")[1]["privacy"]["store_titles"] is True
    elsewhere = Config()
    elsewhere.set("privacy.store_titles", False)
    elsewhere.save()
    assert api("/api/data")[1]["privacy"]["store_titles"] is False
    assert api("/api/config", {"key": "share.include.hours", "value": False})[0] == 200
    now = Config()
    assert now.get("privacy.store_titles") is False and now.get("share.include.hours") is False


@pytest.mark.parametrize("folder, written", [
    ("me", "file:///c%3A/Users/me/work/App"), ("me", "c:/users/ME/work/App"), ("me", "C:\\Users\\me\\work"), ("me too", "file:///c%3A/Users/me%20too/work")])
def test_a_windows_home_folder_is_cut_out_however_its_written(monkeypatch, folder, written):
    monkeypatch.setattr(export.paths, "HOME", "C:\\Users\\" + folder)
    monkeypatch.setattr(export.paths, "SYSTEM", "Windows")
    text = export._home().sub("~", json.dumps(written))
    assert "users" not in text.lower() and "~" in text and "work" in text
