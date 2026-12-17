"""Which account a Claude Code session ran on, as far as that's known. The reason to ask: people see the value per account,
and can keep personal and work use apart. It comes from three places:

  auth.jsonl       what the optional hook noted when the session began (hooks/claude_session_start.py says what's in it)
  .claude.json     of a second settings folder, such as ~/.claude-work: the account id
  the session log  if it names the account itself

Only the first 12 characters of a SHA-256 hash of an id are kept. The ids are random, so the hash can't be turned back, but
somebody who already knows your id could check that it's the same. A folder without an account is kept by its own name
(dir:claude-work), or you couldn't tell which one it is. All of it stays in the database on this computer, except in a file
you make with `pt export`. Nothing of it is in what's published or sent to a company (accounts.scoped).
`pt privacy set auth_fingerprints off` stops it and deletes what was kept.
"""
from __future__ import annotations

from pathlib import Path

from .. import paths
from ..hooks.claude_session_start import account, short_hash
from .util import obj


def folder_account(d: Path) -> tuple[str, str | None]:
    """Whose settings folder this is: (what stands for the account, hash of the account id)."""
    who = account(d)
    return (f"acct:{who}", who) if who else (f"dir:{d.name.lstrip('.')}", None)


def named_in_a_log(account_id) -> str | None:
    return short_hash(account_id) if isinstance(account_id, str) and account_id else None


def read_hook_log(c, tool: str = "claude-code"):
    if not paths.auth_log().exists():
        return

    def line(b, _):
        d = obj(b) or {}
        if d.get("sid") and isinstance(d.get("fp"), str):
            c.auth(d.get("tool", tool), d["sid"], d.get("src"), d["fp"], d.get("account"), d.get("how", "hook"), d.get("ts"))

    c.read_lines(paths.auth_log(), tool, line)
