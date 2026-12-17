"""Who may talk to the local dashboard, and what its pages may do.

Other users' programs and any website open in a browser can reach 127.0.0.1. So every /api call needs the token `pt ui`
made when it started, the Host header must be this address (a website that points its own name here sends its own), and
a request a browser sends on behalf of another site is refused by its Origin. The pages themselves may only load and
contact this server.

The token is new each time and kept nowhere. `pt ui` hands it to your browser in the address, so on a computer that several
people use at once, somebody who lists the running programs while the browser starts could read it and open your dashboard
until you stop `pt ui`. `pt ui --no-open` prints the address instead.
"""
from __future__ import annotations

import base64
import hashlib
import re
import secrets
from http import HTTPStatus

HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
           "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin"}
RULES = "default-src 'none'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; base-uri 'none'"
FORMS = "form-action https: http://localhost:* http://127.0.0.1:*"     # Share has a form that opens a comparison on the site


def refusal(headers, token: str, hosts: set[str], api: bool) -> tuple[HTTPStatus, str] | None:
    """Why a request can't be answered, or None."""
    if (headers.get("Host") or "") not in hosts:
        return HTTPStatus.FORBIDDEN, "bad host"
    origin = headers.get("Origin")
    if origin is not None and origin.removeprefix("http://") not in hosts:
        return HTTPStatus.FORBIDDEN, "bad origin"
    if api and not secrets.compare_digest((headers.get("X-PT-Token") or "").encode(), token.encode()):
        return HTTPStatus.UNAUTHORIZED, "missing or wrong X-PT-Token"
    return None


def page_rules(page: str) -> str:
    """The content security policy for the dashboard: its own files, and the scripts written inside the page itself."""
    inside = re.findall(r"<script>(.*?)</script>", page, re.S)
    hashes = "".join(f" 'sha256-{base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()}'" for s in inside)
    return f"{RULES}; script-src 'self'{hashes}; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; {FORMS}"


# An exported file holds its scripts and data, and has no reason to contact anything.
EXPORT_RULES = f"{RULES}; script-src 'unsafe-inline'; form-action 'none'"
