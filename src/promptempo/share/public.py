"""What counts as public: which model names are, and whether a handle gives your real name away."""
from __future__ import annotations

import getpass
import json
import os
import platform
import re
from pathlib import Path

from .. import paths
from ..analysis.pricing import public_pricer

# A model name is public only if every part of it is an ordinary word of the trade. Anything else
# (a codename, a fine-tune, a company's deployment name) is shown as "Other".
FAMILY = re.compile(r"(claude|gpt|chatgpt|codex|o\d|gemini|gemma|grok|deepseek|qwen|qwq|kimi|glm|minimax|llama|mistral|mixtral|ministral|"
                    r"codestral|devstral|magistral|pixtral|command|nova|phi|nemotron|granite|jamba|ernie|doubao|hunyuan|composer|swe|muse|mercury|mimo|mai)"
                    r"\d{0,2}(\.\d{1,2})?")
PART = re.compile(r"v?\d{1,4}(\.\d{1,2}){0,2}|(20)?2\d{5}|[rkmv]\d(\.\d)?|\d{1,4}x?\d{0,3}[bkm]|a\d{1,3}b|"
                  r"opus|sonnet|haiku|fable|mythos|instant|argon|carbon|hydrogen|neon|helium|astra|luna|sol|terra|ember|spark|wonder|flash|flashx|airx|"
                  r"4o|r7b|[arx]|micro|premier|lightning|seed|mamba|build|non|pro|ultra|lite|nano|mini|max|turbo|preview|latest|exp|experimental|"
                  r"thinking|reasoner|reasoning|chat|coder|code|codex|instruct|vision|audio|image|high|medium|low|fast|live|plus|"
                  r"small|large|tiny|base|maverick|scout|distill|oss|it|air|next|highspeed|for|coding|nemo")
LABEL = re.compile(r"(Opus|Sonnet|Haiku|Fable|Mythos) \d{1,2}(\.\d{1,2})?|Other|Unrecorded model")


def is_public_model(name) -> bool:
    if not isinstance(name, str) or len(name) > 40:
        return False
    first, *rest = name.split("-")
    return bool(LABEL.fullmatch(name) or (FAMILY.fullmatch(first) and all(PART.fullmatch(p) for p in rest)))


def model_ids(models, cfg) -> dict[str, str]:
    """{model id as logged: public model id, or 'Other'}. Only published price lists decide what's known:
    your own prices and aliases don't, because they may name something private."""
    pr, out = public_pricer(cfg), {}
    for m in models:
        if m.startswith("unknown"):
            out[m] = "unknown-model"
            continue
        key, _ = pr.resolve(m)
        key = key and key.rsplit("/", 1)[-1]
        out[m] = key if key and is_public_model(key) else "Other"
    return out


# ---- names that identify you ------------------------------------------------------------

class LooksPersonal(ValueError):
    """The chosen public name matches something that identifies the person."""


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def personal_names() -> dict[str, str]:
    """{name: where it was found}: your user name, git name and email, Claude account, and this computer's name. They're read
    only when you pick a public handle, to warn you if it gives your real name away. They're compared here and forgotten:
    never stored or sent, and the warning says where a match came from."""
    found: dict[str, str] = {}

    def add(value, where, split=True):
        if not isinstance(value, str) or not value.strip():
            return
        for part in {value, *(re.split(r"[\s._+-]+", value) if split else ())}:
            if len(_norm(part)) >= 3:
                found.setdefault(_norm(part), where)

    try:
        add(getpass.getuser(), "your computer's user name")
    except (OSError, KeyError, ImportError):
        pass
    add(paths.HOME.name, "your home folder's name")
    git = ""
    for f in (paths.HOME / ".gitconfig", Path(os.environ.get("XDG_CONFIG_HOME") or paths.HOME / ".config") / "git" / "config"):
        try:
            git += f.read_text(encoding="utf-8", errors="replace") + "\n"
        except OSError:
            pass
    for k, v in re.findall(r"^\s*(name|email)\s*=\s*(.+?)\s*$", git, re.M):
        add(v.strip('"').split("@")[0], f"your git {k}")
    try:
        who = json.loads((paths.HOME / ".claude.json").read_bytes())["oauthAccount"]
        who = who if isinstance(who, dict) else {}
    except (OSError, ValueError, LookupError, TypeError, RecursionError):
        who = {}
    for k, where in (("fullName", "your name"), ("displayName", "your name"), ("organizationName", "your organization's name")):
        add(who.get(k), where + " on your Claude account")
    add(str(who.get("emailAddress") or "").split("@")[0], "your Claude account's email address")
    add(platform.node().split(".")[0], "this computer's name", split=False)
    for generic in ("user", "admin", "root", "home", "laptop", "desktop", "ubuntu", "popos", "the", "and", "organization", "org", "team", "inc", "llc"):
        found.pop(generic, None)
    return found


def check_name(name: str | None, what="handle") -> None:
    """Raise LooksPersonal if a public name gives away who this is."""
    n = _norm(name or "")
    if not n:
        return
    for term, where in personal_names().items():
        if term == n or (len(term) >= 4 and term in n):
            raise LooksPersonal(f"the {what} {name} matches {where}. Pick another, or say it's fine with --real-name")

