"""The encryption behind locked company workspaces. Everything here happens on this computer.

  company key    X25519, made by `pt org lock`. Days of usage are locked to its public half. The private half
                 is never stored in the open: the server keeps copies, each locked to one viewer's computer
  view key       X25519, one per computer of an admin or exec. Opens that computer's copy of the company key
                 It also opens the list of what colleagues see of each other, made for this computer
  employee key   "ptk_...", handed to one person by the company. Holds the company's public key and an
                 Ed25519 key that signs what they send. Taking the public key from the company and not from
                 the server means a server can't swap in its own and read along

Locking is ephemeral X25519, HKDF-SHA256, AES-256-GCM. Contents are padded, so their size says little.
"""
from __future__ import annotations

import hashlib
import json
import os

from cryptography.exceptions import InvalidSignature, InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from ..paths import write_private
from ..share.keys import b64u, canonical, fingerprint, key_dir, unb64u
from ..text import plain

PREFIX, PAD = "ptk_", 1024
RAW = (serialization.Encoding.Raw, serialization.PublicFormat.Raw)


class VaultError(ValueError):
    pass


def _private_bytes(k) -> bytes:
    return k.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())


def _public(k) -> str:
    return b64u(k.public_key().public_bytes(*RAW))


def _derive(secret: bytes, salt: bytes, info: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info.encode()).derive(secret)


def _theirs(public: str) -> X25519PublicKey:
    """Somebody's public key as text -> a key."""
    try:
        return X25519PublicKey.from_public_bytes(unb64u(public))
    except (ValueError, TypeError) as e:
        raise VaultError("that isn't a valid public key") from e


def is_public(public) -> bool:
    try:
        return bool(_theirs(public))
    except VaultError:
        return False


def code(public: str) -> str:
    """Short form of a public key, for two people to compare."""
    return fingerprint(unb64u(public)).removeprefix("pt-")


# ---- locking ---------------------------------------------------------------------------

def _shared(mine: X25519PrivateKey, to: X25519PublicKey) -> bytes:
    try:
        return mine.exchange(to)
    except ValueError as e:         # a public key picked so that everybody gets the same secret
        raise VaultError("that isn't a valid public key") from e


def seal(public: str, data: bytes, about: list) -> str:
    """Lock data so only the holder of the private key can open it. `about` is bound in: opening it as
    anything else fails."""
    eph, to = X25519PrivateKey.generate(), _theirs(public)
    mine = eph.public_key().public_bytes(*RAW)
    key = _derive(_shared(eph, to), mine + unb64u(public), "promptempo seal v1")
    return b64u(mine + AESGCM(key).encrypt(bytes(12), data, canonical(about)))      # the key is used once, so a fixed nonce is fine


def unseal(private: X25519PrivateKey, blob: str, about: list) -> bytes:
    try:
        raw, to = unb64u(blob), private.public_key().public_bytes(*RAW)
        key = _derive(private.exchange(X25519PublicKey.from_public_bytes(raw[:32])), raw[:32] + to, "promptempo seal v1")
        return AESGCM(key).decrypt(bytes(12), raw[32:], canonical(about))
    except (InvalidTag, ValueError) as e:
        raise VaultError("that can't be opened with this key, or it was changed") from e


def seal_from(private: X25519PrivateKey, public: str, data: bytes, about: list) -> str:
    """Like seal(), but whoever opens it can also tell that it came from the holder of `private`."""
    eph, to = X25519PrivateKey.generate(), _theirs(public)
    mine = eph.public_key().public_bytes(*RAW)
    key = _derive(_shared(eph, to) + _shared(private, to), mine + unb64u(public) + unb64u(_public(private)), "promptempo from v1")
    return b64u(mine + AESGCM(key).encrypt(bytes(12), data, canonical(about)))


def unseal_from(sender: str, private: X25519PrivateKey, blob: str, about: list) -> bytes:
    try:
        raw, them = unb64u(blob), X25519PublicKey.from_public_bytes(unb64u(sender))
        key = _derive(private.exchange(X25519PublicKey.from_public_bytes(raw[:32])) + private.exchange(them), raw[:32] + unb64u(_public(private)) + unb64u(sender), "promptempo from v1")
        return AESGCM(key).decrypt(bytes(12), raw[32:], canonical(about))
    except (InvalidTag, ValueError) as e:
        raise VaultError("that wasn't made by your company, or it was changed") from e


# ---- what colleagues see of each other ---------------------------------------------------

def lock_board(private: X25519PrivateKey, company: str, made: str, board: dict, readers: list[str]) -> dict:
    """Lock a list for everybody: once, with a new key, and that key separately for each reader's computer. A new key every
    time means somebody who left can't open the next list. The company key vouches for it, so the server can't make one up."""
    key, data = AESGCM.generate_key(256), json.dumps(board, separators=(",", ":")).encode()
    blob = b64u(AESGCM(key).encrypt(bytes(12), data + b" " * (-len(data) % PAD), canonical(["promptempo.board", company, made])))
    about = ["promptempo.board-key", company, made, b64u(hashlib.sha256(blob.encode()).digest())]
    return {"blob": blob, "keys": [{"to": r, "wrapped": seal_from(private, r, key, about)} for r in readers if is_public(r)]}


def open_board(sender: str, company: str, made: str, blob: str, wrapped: str) -> dict:
    key = unseal_from(sender, view_key()[0], wrapped, ["promptempo.board-key", company, made, b64u(hashlib.sha256(blob.encode()).digest())])
    try:
        return json.loads(AESGCM(key).decrypt(bytes(12), unb64u(blob), canonical(["promptempo.board", company, made])))
    except (InvalidTag, ValueError) as e:
        raise VaultError("the list was changed on the way") from e


# ---- the company key -------------------------------------------------------------------

def new_company_key() -> tuple[X25519PrivateKey, str]:
    k = X25519PrivateKey.generate()
    return k, _public(k)


def wrap(private: X25519PrivateKey, company: str, view_public: str) -> str:
    return seal(view_public, _private_bytes(private), ["promptempo.company-key", company, _public(private)])


def unwrap(wrapped: str, company: str, public: str) -> X25519PrivateKey:
    k = X25519PrivateKey.from_private_bytes(unseal(view_key()[0], wrapped, ["promptempo.company-key", company, public]))
    if _public(k) != public:
        raise VaultError("the server sent a company key that doesn't match")
    return k


def _label_key(private: X25519PrivateKey) -> AESGCM:
    return AESGCM(_derive(_private_bytes(private), b"", "promptempo names v1"))


def lock_label(private: X25519PrivateKey, company: str, upload_public: str, name: str, team: str = "") -> str:
    """An employee's name and team, locked. Only an admin can make one that opens, so it also proves the key is real."""
    nonce, text = os.urandom(12), json.dumps({"name": name, "team": team})
    return b64u(nonce + _label_key(private).encrypt(nonce, text.encode(), canonical(["promptempo.label", company, upload_public])))


def open_label(private: X25519PrivateKey, company: str, upload_public: str, label: str) -> dict | None:
    """{name, team}, or None for a key no admin made."""
    try:
        raw = unb64u(label)
        d = json.loads(_label_key(private).decrypt(raw[:12], raw[12:], canonical(["promptempo.label", company, upload_public])))
        return {k: plain(d[k]) for k in ("name", "team")}
    except (InvalidTag, ValueError, KeyError, TypeError):
        return None


# ---- employee keys ---------------------------------------------------------------------

def new_employee_key(company: str, public: str) -> tuple[str, str]:
    """(the key to hand over, its public half)"""
    k = Ed25519PrivateKey.generate()
    raw = unb64u(company) + unb64u(public) + _private_bytes(k)
    return PREFIX + b64u(raw + hashlib.sha256(raw).digest()[:4]), _public(k)


def is_key(text: str) -> bool:
    return text.strip().startswith(PREFIX)


def parse_key(text: str) -> dict:
    """{company, public, seed}"""
    try:
        raw = unb64u("".join(text.split()).removeprefix(PREFIX))
    except ValueError:
        raw = b""
    if len(raw) != 80 or hashlib.sha256(raw[:-4]).digest()[:4] != raw[-4:]:
        raise VaultError("that company key isn't complete: copy all of it, starting at ptk_")
    return {"company": b64u(raw[:12]), "public": b64u(raw[12:44]), "seed": b64u(raw[44:76])}


def _uploader(key: dict) -> Ed25519PrivateKey:
    return Ed25519PrivateKey.from_private_bytes(unb64u(key["seed"]))


def proof(key: dict, device: str, issued: str) -> dict:
    """Shows the server that this computer holds the employee key, for this one request."""
    k = _uploader(key)
    return {"key": _public(k), "sig": b64u(k.sign(canonical({"kind": "promptempo.key", "company": key["company"], "device": device, "issued": issued})))}


def lock_day(key: dict, device: str, issued: str, day: str, rows: list[dict], also: dict | None = None) -> dict:
    """`also` is what else an admin's app needs to know from this person and not from the server: `reader`, this computer's
    key for opening what colleagues see, and `team`, how much of their own numbers they agreed to show them."""
    k = _uploader(key)
    doc = {"company": key["company"], "day": day, "device": device, "issued": issued, "rows": rows, **(also or {})}
    data = json.dumps({**doc, "sig": b64u(k.sign(canonical(doc)))}, separators=(",", ":")).encode()
    data += b" " * (-len(data) % PAD)
    return {"day": day, "blob": seal(key["public"], data, ["promptempo.day", key["company"], _public(k), day])}


def open_day(private: X25519PrivateKey, company: str, upload_public: str, day: str, blob: str) -> dict:
    """Open one day and check that the employee key it claims really signed it."""
    doc = json.loads(unseal(private, blob, ["promptempo.day", company, upload_public, day]))
    sig = doc.pop("sig", None) if isinstance(doc, dict) else None
    if not isinstance(sig, str):
        raise VaultError("a day wasn't signed")
    try:
        Ed25519PublicKey.from_public_bytes(unb64u(upload_public)).verify(unb64u(sig), canonical(doc))
    except (InvalidSignature, ValueError) as e:
        raise VaultError("a day wasn't signed by the key it claims") from e
    if doc.get("company") != company or doc.get("day") != day:
        raise VaultError("a day was moved")
    return doc


# ---- what this computer keeps -------------------------------------------------------------

# Keys and the colleagues' list are files in the data folder that only this user can read. They aren't behind a password:
# somebody with access to your files could use them. An employee key can be taken back by the company (`pt org revoke`).

def view_key() -> tuple[X25519PrivateKey, str]:
    """This computer's own key for opening the company key, if its owner is an admin or exec."""
    p = key_dir() / "view_x25519.key"
    if p.exists():
        k = X25519PrivateKey.from_private_bytes(unb64u(p.read_text(encoding="utf-8").strip()))
    else:
        k = X25519PrivateKey.generate()
        write_private(p, b64u(_private_bytes(k)))
    return k, _public(k)


def _book() -> dict:
    p = key_dir() / "companies.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _note(company: str, **values):
    book = _book()
    row = {k: v for k, v in {**book.get(company, {}), **values}.items() if v is not None}
    book.pop(company, None)
    if row:
        book[company] = row
    write_private(key_dir() / "companies.json", json.dumps(book, indent=2))


def employee_key(company: str) -> dict | None:
    row = _book().get(company) or {}
    return {"company": company, "public": row["public"], "seed": row["seed"]} if row.get("seed") else None


def keep_employee_key(key: dict):
    _note(key["company"], public=key["public"], seed=key["seed"])


def forget_employee_key(company: str):
    _note(company, seed=None)


def forget(company: str):
    _note(company, seed=None, public=None, board=None)


def trusted(company: str) -> str | None:
    """The company public key this computer has agreed on."""
    return (_book().get(company) or {}).get("public")


def last_board(company: str) -> dict | None:
    """The newest list of colleagues this computer opened: {made, at, board}."""
    return (_book().get(company) or {}).get("board")


def keep_board(company: str, made: str, at: str, board: dict):
    _note(company, board={"made": made, "at": at, "board": board})


def trust(company: str, public: str):
    _note(company, public=public)
