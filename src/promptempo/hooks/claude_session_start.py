"""The Claude Code hook: notes which account or API key a session runs on.

What it is for
  People use Claude Code with more than one account or API key. Its logs mostly don't say which one a session ran on.
  This notes it, so usage can be shown per account. Nothing else needs it: without the hook, everything else works and
  those sessions say "Not recorded".

When it runs
  Only if you added it with `pt setup`, which shows what it adds and asks first. Claude Code then starts it at the
  beginning of each session. `pt setup --uninstall` takes it out again.

What it reads
  - From what Claude Code passes in: the session id. The rest of that message is ignored.
  - These environment variables, if Claude Code passes them on: CLAUDE_CODE_USE_BEDROCK, AWS_PROFILE,
    CLAUDE_CODE_USE_VERTEX, ANTHROPIC_VERTEX_PROJECT_ID, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_API_KEY,
    CLAUDE_CODE_OAUTH_TOKEN and CLAUDE_CONFIG_DIR.
  - From Claude Code's file .claude.json: the account id, and only when none of the keys above is set. The name and email
    address in that file aren't used.
  - Promptempo's own settings, and the variables that say where those and its data folder are (paths.py, managed.py).
  It doesn't open prompts, replies, code or project files, and doesn't look at other programs. So a key that Claude Code
  gets in another way, or doesn't pass on, isn't seen here, and the session counts for the signed-in account.

What it writes
  One line at the end of auth.jsonl in Promptempo's data folder (`pt doctor` shows where that is):

    {"tool": "claude-code", "sid": "00000000-0000-4000-8000-000000000000", "ts": 1767225600.0, "src": "API key",
     "fp": "key:0123456789ab", "account": null, "how": "hook"}

  "fp" holds the first 12 characters of a SHA-256 hash, and nothing is written in a readable form: no key, token,
  account id, profile or project name. Keys, tokens and account ids are long and random, so the hash can't be turned
  back into them. An AWS profile or Google project has a name people can guess: somebody who reads this file and
  guesses it could confirm it. On macOS and Linux only you can read the file. On Windows it's in your own user folder.

What it never does
  - Use the network, or start another program.
  - Change Claude Code, its settings or any other file.
  - Print anything. Claude Code would add that to the conversation.
  - Block a session or make it fail. Whatever goes wrong in here, it ends with exit code 0. `pt setup` also tells
    Claude Code to stop it after 5 seconds. If you remove Promptempo and leave the hook in, Python can't find this file:
    Claude Code then reports an error and goes on.

Privacy
  Nothing written here is in a published profile or in what's sent to a company. It only decides which sessions are
  counted in them. A file you make with `pt export html` or `pt export json` does hold it: for each account the "fp" from
  above, the kind of sign-in and the name you gave it. So look before you pass one on.
  `pt privacy set auth_fingerprints off` turns all of this off: the hook then writes nothing, and what it wrote before is
  deleted.

It does the same on Windows, macOS and Linux. tests/setup/test_hook.py checks what is said here.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

try:
    from promptempo import paths
    from promptempo.config import Config
except BaseException:               # no home folder, or Promptempo is half removed
    if __name__ != "__main__":
        raise
    sys.exit(0)


def short_hash(secret: str) -> str:
    return hashlib.sha256(secret.encode(errors="surrogateescape")).hexdigest()[:12]


def account(folder) -> "str | None":
    """A hash of the account id of who is signed in there. The name and email address next to it are passed over."""
    try:
        found = json.loads((Path(folder) / ".claude.json").read_bytes())["oauthAccount"]["accountUuid"]
    except (OSError, ValueError, LookupError, TypeError, RecursionError):
        return None
    return short_hash(found) if isinstance(found, str) and found else None


def credential(env) -> "tuple[str, str, str | None] | None":
    """(kind of sign-in, what stands for it, hash of the account id), in the order Claude Code itself picks one."""
    if env.get("CLAUDE_CODE_USE_BEDROCK"):
        return "Amazon Bedrock", "aws:" + short_hash(env.get("AWS_PROFILE", "default")), None
    if env.get("CLAUDE_CODE_USE_VERTEX"):
        return "Google Vertex", "gcp:" + short_hash(env.get("ANTHROPIC_VERTEX_PROJECT_ID", "?")), None
    for name, kind, short in (("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "bearer"), ("ANTHROPIC_API_KEY", "API key", "key"),
                              ("CLAUDE_CODE_OAUTH_TOKEN", "Long-lived token", "tok")):
        if env.get(name):
            return kind, f"{short}:{short_hash(env[name])}", None
    who = account(env.get("CLAUDE_CONFIG_DIR") or paths.HOME)
    return ("claude.ai login", f"acct:{who}", who) if who else None


def main() -> None:
    if not Config().privacy("store_auth_fingerprints"):
        return
    session = json.loads(sys.stdin.buffer.read(1 << 20)).get("session_id")
    found = credential(os.environ)
    if not isinstance(session, str) or not session or not found:
        return
    kind, stands_for, who = found
    paths.append_private(paths.auth_log(), json.dumps(
        {"tool": "claude-code", "sid": session, "ts": time.time(), "src": kind, "fp": stands_for, "account": who, "how": "hook"}))


if __name__ == "__main__":
    try:
        main()
    except BaseException:           # also the SystemExit of a settings file that can't be read
        pass
    sys.exit(0)
