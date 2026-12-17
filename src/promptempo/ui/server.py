"""The local web server behind `pt ui`. It only listens on 127.0.0.1; security.py decides who gets an answer."""
from __future__ import annotations

import json
import secrets
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources

from ..config import Config
from . import api, security
from .export import web_built, web_root

FALLBACK = """<!doctype html><meta charset="utf-8"><title>Promptempo</title>
<body style="font-family:system-ui;max-width:640px;margin:60px auto;line-height:1.5">
<h1>Promptempo</h1><p>The web app hasn't been built in this install. Run <code>npm run build</code> in <code>web/</code>,
or use <code>pt tui</code> / <code>pt stats</code>. The API is up: <code>/api/data</code>.</p></body>"""
FONTS = {"IBMPlexSans-Variable.ttf", "IBMPlexMono-Regular.ttf", "IBMPlexMono-Medium.ttf"}
FILES = {"assets/app.js": "text/javascript; charset=utf-8", "assets/app.css": "text/css; charset=utf-8"}
MAX_BODY = 1_000_000


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "promptempo", ""
    timeout = 30                                # seconds a connection may stay silent
    state: api.State
    hosts: set[str]

    def log_message(self, fmt, *args):          # quiet
        pass

    def _send(self, code: int, body: bytes, kind: str = "application/json", keep: bool = False, rules: str = "default-src 'none'; frame-ancestors 'none'"):
        self.send_response(code)
        for k, v in {**security.HEADERS, "Content-Type": kind, "Content-Length": str(len(body)), "Content-Security-Policy": rules,
                     "Cache-Control": "max-age=86400" if keep else "no-store"}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, code: int, text: str):
        self._send(code, json.dumps({"error": text}).encode())

    def _body(self) -> dict:
        size = self.headers.get("Content-Length") or "0"
        if not (size.isascii() and size.isdigit()) or self.headers.get("Transfer-Encoding"):
            raise ValueError("bad request")
        if int(size) > MAX_BODY:
            raise ValueError("request too large")
        try:
            body = json.loads(self.rfile.read(int(size)) or b"{}")
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, dict):
            raise ValueError("the request must be a JSON object")
        return body

    def _answer(self, routes: dict, path: str, read):
        try:
            route = routes.get(path)
            if not route:
                return self._error(404, "not found")
            self.state.look_again()
            r = route(self.state, read())
            return self._send(200, r, "image/png") if isinstance(r, bytes) else self._send(200, json.dumps(r).encode())
        except OSError as e:                    # the browser went away, or a file is in the way
            return None if isinstance(e, ConnectionError) else self._error(500, f"{type(e).__name__}: {e}")
        except ValueError as e:                 # includes everything meant for the person to read
            return self._error(400, str(e))
        except Exception as e:                  # say it, and keep the server running
            return self._error(500, f"{type(e).__name__}: {e}")

    def _allowed(self, is_api: bool) -> bool:
        no = security.refusal(self.headers, self.state.token, self.hosts, is_api)
        if no:
            self._error(*no)
        return not no

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        is_api = u.path.startswith("/api/")
        if self._allowed(is_api):
            if is_api:
                self._answer(api.GET, u.path, lambda: {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()})
            else:
                self._file(u.path.lstrip("/"))

    def do_POST(self):
        if self._allowed(True):
            self._answer(api.POST, urllib.parse.urlsplit(self.path).path, self._body)

    def _file(self, name: str):
        """Only files known by name are served, so no path from a request ever reaches the disk."""
        folder, _, font = name.rpartition("/")
        if folder == "fonts":                   # ours, so the page has no reason to ask anybody else
            if font not in FONTS:
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            return self._send(200, resources.files("promptempo").joinpath("share", "assets", font).read_bytes(), "font/ttf", keep=True)
        if not web_built():
            return self._send(200, FALLBACK.encode(), "text/html; charset=utf-8", rules=security.RULES)
        if name in FILES:
            return self._send(200, (web_root() / name).read_bytes(), FILES[name])
        page = (web_root() / "index.html").read_text(encoding="utf-8")
        self._send(200, page.encode(), "text/html; charset=utf-8", rules=security.page_rules(page))


def listen(cfg: Config, port: int = 0, token: str | None = None) -> tuple[ThreadingHTTPServer, api.State]:
    """A server ready to run. Port 0 picks a free one."""
    state = api.State(cfg, token or secrets.token_urlsafe(24))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), type("H", (Handler,), {"state": state, "hosts": set()}))
    at = httpd.server_address[1]
    httpd.RequestHandlerClass.hosts |= {f"127.0.0.1:{at}", f"localhost:{at}"}
    return httpd, state


def serve(cfg: Config, port: int = 0, open_browser: bool = True, on_ready=None):
    httpd, state = listen(cfg, port)
    url = f"http://127.0.0.1:{httpd.server_address[1]}/?token={state.token}"
    if on_ready:
        on_ready(url)
    if open_browser:
        threading.Timer(0.4, webbrowser.open, (url,)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
