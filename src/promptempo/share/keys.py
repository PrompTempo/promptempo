"""Signing keys (Ed25519), made on this computer the first time one is needed.

They're in the folder keys/ of Promptempo's data folder and never sent: the public half goes along with a signature, the
private half stays. On macOS and Linux only you can read them; on Windows they're in your own user folder. They aren't
protected by a password, so somebody who can read your files could sign as this computer. `pt privacy wipe` deletes
them. They have nothing to do with the keys of your AI tools, which Promptempo never stores.

The key signs stat cards, profiles and what goes to a company. A signature proves a card wasn't altered and came from
this device's key; it can't prove the underlying logs are genuine (they're local files), so a
public server should treat signed stats as self-reported, attributable and tamper-evident.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .. import paths


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def fingerprint(pub_raw: bytes) -> str:
    """Short, human-checkable id for a public key: 'pt-XXXX-XXXX-XXXX-XXXX'."""
    d = base64.b32encode(hashlib.sha256(pub_raw).digest()).decode()[:16]
    return "pt-" + "-".join(d[i:i + 4] for i in range(0, 16, 4))


def key_dir():
    return paths.ensure_private_dir(paths.data_dir() / "keys")


def load_or_create(name: str = "device") -> tuple[Ed25519PrivateKey, dict]:
    """'leaderboard' signs everything that goes to the site: profiles, signing in, and what a company gets. 'device' signs stat
    cards, so nobody can match a card to a public handle. The site knows which handle and which workspaces are yours. In an
    encrypted workspace, the people who can open your days find the public half of 'leaderboard' in them, but no profile
    shows it."""
    kd = key_dir()
    priv_p, info_p = kd / f"{name}_ed25519.pem", kd / f"{name}_ed25519.json"
    try:
        info = json.loads(info_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    if not priv_p.exists():
        new = Ed25519PrivateKey.generate()
        paths.write_private(priv_p, new.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        info = {"created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    key = serialization.load_pem_private_key(priv_p.read_bytes(), password=None)      # always the one on disk: another process may have made it
    pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    full = {**info, "public_key": b64u(pub), "fingerprint": fingerprint(pub), "algorithm": "ed25519"}
    if full != info:
        paths.write_private(info_p, json.dumps(full, indent=2))
    return key, full


def _js_numbers(o):
    """Write numbers the way JavaScript's JSON does: a whole-number float (34.0) becomes an integer (34).
    Without this, a card that passed through a browser or any JS tool (JSON.parse + JSON.stringify)
    would fail verification although no value changed."""
    if isinstance(o, dict):
        return {k: _js_numbers(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_js_numbers(v) for v in o]
    if isinstance(o, float) and o.is_integer() and abs(o) < 2 ** 53:
        return int(o)
    return o


def canonical(obj: dict) -> bytes:
    """Bytes that get signed: sorted keys, no whitespace, JS-style numbers, UTF-8."""
    return json.dumps(_js_numbers(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def sign(obj: dict, name: str = "device") -> dict:
    """Return obj with a 'signature' block over its canonical JSON (excluding the signature)."""
    key, info = load_or_create(name)
    body = _js_numbers({k: v for k, v in obj.items() if k != "signature"})   # what's shown is exactly what's signed
    sig = key.sign(canonical(body))
    return {**body, "signature": {"alg": "ed25519", "public_key": info["public_key"], "key": info["fingerprint"], "sig": b64u(sig)}}


def verify(obj: dict) -> tuple[bool, str, str]:
    """(valid, key fingerprint, reason)."""
    s = obj.get("signature") if isinstance(obj, dict) else None
    if not isinstance(s, dict) or not all(isinstance(v, str) for v in s.values()):
        return False, "", "missing or unsupported signature"
    if s.get("alg") != "ed25519" or not s.get("public_key") or not s.get("sig"):
        return False, s.get("key", ""), "missing or unsupported signature"
    try:
        pub_raw = unb64u(s["public_key"])
        pub = Ed25519PublicKey.from_public_bytes(pub_raw)
    except ValueError:
        return False, s.get("key", ""), "malformed public key"
    fp = fingerprint(pub_raw)
    if s.get("key") and s["key"] != fp:
        return False, fp, "key fingerprint doesn't match the public key"
    body = {k: v for k, v in obj.items() if k != "signature"}
    try:
        pub.verify(unb64u(s["sig"]), canonical(body))
    except (InvalidSignature, ValueError, RecursionError):
        return False, fp, "signature does not match the contents (the card was changed after signing)"
    return True, fp, "signature valid"
