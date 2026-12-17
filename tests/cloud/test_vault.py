"""The encryption on its own: what opens, what doesn't, and the exact forms docs/protocol.md gives."""
import hashlib
import json

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from promptempo.cloud import admin, client, vault
from promptempo.cloud.vault import b64u, unb64u

CID = vault.b64u(b"x" * 12)


def test_days_open_only_for_the_company_and_only_unchanged(home, cfg):
    private, public = vault.new_company_key()
    text, upload = vault.new_employee_key(CID, public)
    blob = vault.lock_day(vault.parse_key(text), "dev", "2026-12-01T00:00:00+00:00", "2026-12-01", [{"cost": 1.5}], {"team": "off"})["blob"]
    assert vault.open_day(private, CID, upload, "2026-12-01", blob)["rows"] == [{"cost": 1.5}]
    for key, day, b in ((vault.new_company_key()[0], "2026-12-01", blob), (private, "2026-12-02", blob), (private, "2026-12-01", blob[:-4] + "AAAA")):
        with pytest.raises(vault.VaultError):
            vault.open_day(key, CID, upload, day, b)
    with pytest.raises(vault.VaultError):
        vault.parse_key(text[:-2])


def test_the_list_for_colleagues(home, cfg):
    private, public = vault.new_company_key()
    made, me = "2026-12-01T00:00:00+00:00", vault.view_key()[1]
    board = {"level": "totals", "people": [{"name": "Sam Rivera", "cost": 12.5, "prompts": 3}]}
    got = vault.lock_board(private, CID, made, board, [me, vault.new_company_key()[1]])
    mine, theirs = got["keys"][0]["wrapped"], got["keys"][1]["wrapped"]
    assert vault.open_board(public, CID, made, got["blob"], mine) == board
    assert "Sam" not in json.dumps(got)
    forged = vault.lock_board(vault.new_company_key()[0], CID, made, board, [me])
    for blob, key, when in ((got["blob"], theirs, made), (forged["blob"], forged["keys"][0]["wrapped"], made), (forged["blob"], mine, made),
                            (got["blob"], mine, "2027-01-01T00:00:00+00:00")):
        with pytest.raises(vault.VaultError):
            vault.open_board(public, CID, when, blob, key)


def test_only_people_who_agreed_are_listed():
    data = {"company": "Larkfield", "since": "2026-11-18", "to": "2026-12-17",
            "rows": [{"p": p, "day": "2026-12-01", "tool": "codex", "model": "x", "cost": 5.0, "prompts": 2} for p in range(4)],
            "people": [{"id": i, "name": n, "team": "", "off": i == 3} for i, n in enumerate(("Ruth", "Sam", "Hana", "Gone"))],
            "show": {0: {"readers": ["a"], "team": "tools"}, 1: {"readers": ["b"], "team": "totals"}, 3: {"readers": ["c"], "team": "tools"}}}
    assert [p["name"] for p in admin.team_list(data, "tools")["people"]] == ["Ruth"]
    both = admin.team_list(data, "totals")["people"]
    assert [p["name"] for p in both] == ["Ruth", "Sam"] and set(both[0]) == {"name", "cost", "prompts"}


def test_rules_that_show_more_need_a_new_yes():
    base = {"compare": "sealed", "detail": "tools", "keep_days": 730, "push_hours": 0}
    assert client.looser(base, {**base, "team": "totals"}) and client.looser({**base, "team": "totals"}, {**base, "team": "tools"})
    assert not client.looser({**base, "team": "tools"}, base)


def test_every_lock_is_different_and_says_little(home):
    private, public = vault.new_company_key()
    blobs = [vault.seal(public, b"same", ["x"]) for _ in range(50)]
    assert len({b[:43] for b in blobs}) == 50 and len(set(blobs)) == 50         # a new key each time, so the fixed nonce is never used twice with one
    key = vault.parse_key(vault.new_employee_key(CID, public)[0])
    sizes = {len(vault.lock_day(key, "d", "i", "2026-12-01", [{"cost": c}])["blob"]) for c in (0, 1.25, 123456.789)}
    assert len(sizes) == 1


def test_what_a_blob_is_bound_to(home):
    private, public = vault.new_company_key()
    blob = vault.seal(public, b"data", ["a", "b"])
    assert vault.unseal(private, blob, ["a", "b"]) == b"data"
    for about in (["a", "c"], ["ab"], ["a"], []):
        with pytest.raises(vault.VaultError):
            vault.unseal(private, blob, about)
    wrapped = vault.wrap(private, CID, vault.view_key()[1])
    assert vault._public(vault.unwrap(wrapped, CID, public)) == public
    for company, claimed in ((b64u(b"y" * 12), public), (CID, vault.new_company_key()[1])):
        with pytest.raises(vault.VaultError):
            vault.unwrap(wrapped, company, claimed)
    label = vault.lock_label(private, CID, "key", "Sam")
    assert vault.open_label(private, CID, "key", label) == {"name": "Sam", "team": ""} and vault.open_label(private, CID, "other", label) is None
    assert vault.open_label(private, CID, "key", "nonsense") is vault.open_label(private, CID, "key", "") is None


@pytest.mark.parametrize("bad", ["", "A", "AAAA", "not base64 \u00e9", b64u(bytes(32)), b64u(b"\x01" + bytes(31)), b64u(bytes(31)), None, 5, ["x"]])
def test_public_keys_that_are_not(bad):
    """Including the few that would give everybody the same secret."""
    with pytest.raises(vault.VaultError):
        vault.seal(bad, b"data", [])


@pytest.mark.parametrize("bad", ["", "ptk_", "ptk_AAAA", "hello", "ptk_\u00e9"])
def test_employee_keys_that_are_not(bad):
    with pytest.raises(vault.VaultError):
        vault.parse_key(bad)
    assert vault.parse_key("  " + (text := vault.new_employee_key(CID, b64u(b"p" * 32))[0])[:40] + "\n " + text[40:])["company"] == CID     # pasted over two lines


def test_the_forms_in_the_protocol(home):
    """The same steps written out from docs/protocol.md with nothing but the cryptography package, both ways."""
    canonical = lambda v: json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    raw = lambda k: k.public_key().public_bytes_raw()
    derive = lambda secret, salt, info: AESGCM(HKDF(hashes.SHA256(), 32, salt, info).derive(secret))
    day, company = "2026-12-01", X25519PrivateKey.generate()
    text, upload = vault.new_employee_key(CID, b64u(raw(company)))
    whole = unb64u(text.removeprefix("ptk_"))
    assert (whole[:12], whole[12:44], whole[76:]) == (b"x" * 12, raw(company), hashlib.sha256(whole[:76]).digest()[:4])
    employee = Ed25519PrivateKey.from_private_bytes(whole[44:76])
    assert upload == b64u(raw(employee))

    # opening a day the app locked
    blob = unb64u(vault.lock_day(vault.parse_key(text), "dev", "now", day, [{"cost": 34.0, "name": "caf\u00e9"}], {"team": "off"})["blob"])
    secret = company.exchange(X25519PublicKey.from_public_bytes(blob[:32]))
    plain = derive(secret, blob[:32] + raw(company), b"promptempo seal v1").decrypt(bytes(12), blob[32:], canonical(["promptempo.day", CID, upload, day]))
    doc = json.loads(plain)
    assert len(plain) % 1024 == 0
    employee.public_key().verify(unb64u(doc.pop("sig")), canonical({**doc, "rows": [{"cost": 34, "name": "caf\u00e9"}]}))

    # and the app opening one locked by hand
    doc = {"company": CID, "day": day, "device": "d", "issued": "now", "rows": []}
    body = json.dumps({**doc, "sig": b64u(employee.sign(canonical(doc)))}).encode()
    once = X25519PrivateKey.generate()
    box = derive(once.exchange(company.public_key()), raw(once) + raw(company), b"promptempo seal v1")
    made = b64u(raw(once) + box.encrypt(bytes(12), body + b" " * (-len(body) % 1024), canonical(["promptempo.day", CID, upload, day])))
    assert vault.open_day(company, CID, upload, day, made) == doc

    # a list for colleagues
    view, reader = vault.view_key()
    got = vault.lock_board(company, CID, day, {"people": []}, [reader])
    wrapped = unb64u(got["keys"][0]["wrapped"])
    once = X25519PublicKey.from_public_bytes(wrapped[:32])
    about = ["promptempo.board-key", CID, day, b64u(hashlib.sha256(got["blob"].encode()).digest())]
    key = derive(view.exchange(once) + view.exchange(company.public_key()), wrapped[:32] + raw(view) + raw(company), b"promptempo from v1").decrypt(bytes(12), wrapped[32:], canonical(about))
    assert json.loads(AESGCM(key).decrypt(bytes(12), unb64u(got["blob"]), canonical(["promptempo.board", CID, day]))) == {"people": []}
