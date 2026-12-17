"""The only module that can reach the internet. Everything that goes online passes through fetch().

Three files use it: cloud/client.py (signing in, publishing, sending to a company), analysis/pricing.py (the public
price list) and setup/updates.py (is there a newer version). Each asks Config.allow() first, which says no until you run
`pt online`. tests/test_package.py fails if another file uses it, or imports what it would take to go around it.

  - Only https with its certificate checked, or plain http to this computer itself.
  - A redirect to another address is refused, so nothing sent can end up somewhere else.
  - Every request says "promptempo" and the version. No id of yours or of this computer is added here.
  - Answers are limited in size and time. They're data: nothing that comes back is run.
"""
from __future__ import annotations

import http.client
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import __version__

USER_AGENT = f"promptempo/{__version__}"
LOOPBACK = ("127.0.0.1", "localhost", "::1")
MAX_BYTES = 32 << 20
MAX_HOPS = 3


class NetError(Exception):
    """Nothing usable came back: a refused address, no connection, or too much of an answer."""


@dataclass
class Answer:
    status: int
    headers: http.client.HTTPMessage
    body: bytes


class _AsIs(urllib.request.HTTPErrorProcessor):
    """Hand back every answer as it is, so urllib never follows a redirect by itself."""

    def http_response(self, request, response):
        return response

    https_response = http_response


def origin(url: str) -> str:
    """The site an address is on, as browsers write it: https://promptempo.com. Every signed request names it."""
    u = check_url(url)
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    port = "" if u.port in (None, {"https": 443, "http": 80}[u.scheme]) else f":{u.port}"
    return f"{u.scheme}://{host}{port}"


def check_url(url: str) -> urllib.parse.SplitResult:
    """Only https, or plain http to this computer. Raises NetError."""
    try:
        u = urllib.parse.urlsplit(url)
        host, _ = u.hostname, u.port
    except ValueError:
        raise NetError("that isn't a web address") from None
    if not host or u.username is not None or any(c <= " " or c == "\x7f" for c in url):
        raise NetError("that isn't a web address")
    if u.scheme != "https" and not (u.scheme == "http" and host in LOOPBACK):
        raise NetError("refusing to use plain http with a server that isn't on this computer")
    return u


def fetch(url: str, body: bytes | None = None, headers: dict | None = None, timeout: float = 20, limit: int = MAX_BYTES) -> Answer:
    """GET, or POST with a body. Certificates are checked. A redirect is only followed for a GET, and only to the
    same host, so neither what's sent nor a sign-in token can end up somewhere else."""
    opener, until = urllib.request.build_opener(_AsIs), time.monotonic() + 5 * timeout
    origin = check_url(url)[:2]
    for _ in range(MAX_HOPS):
        req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
        try:
            with opener.open(req, timeout=timeout) as r:
                if r.status not in (301, 302, 303, 307, 308):
                    return Answer(r.status, r.headers, _read(r, limit, until))
                url = urllib.parse.urljoin(url, r.headers.get("Location") or "")
        except urllib.error.URLError as e:
            raise NetError(str(e.reason)) from e
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise NetError(str(e) or type(e).__name__) from e
        if body is not None or check_url(url)[:2] != origin:
            raise NetError("it tried to send us to another address, which isn't allowed")
    raise NetError("it kept redirecting")


def _read(r, limit: int, until: float) -> bytes:
    parts, n = [], 0
    while part := r.read1(1 << 16):
        n += len(part)
        if n > limit:
            raise OSError(f"the answer is bigger than {limit >> 20} MB")
        if time.monotonic() > until:
            raise OSError("the answer took too long")
        parts.append(part)
    return b"".join(parts)
