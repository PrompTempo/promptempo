# How the app and the site talk

The app's side is `src/promptempo/cloud/client.py`, `vault.py` and `share/keys.py`. The site is a project of its own. Signatures and encryption are described completely enough to write them again in another language. `tests/cloud/test_vault.py` does that for a day, an employee key and a colleagues' list, with nothing but a cryptography library.

## Signed requests

Each computer has an Ed25519 key that never leaves it. Every request is a JSON document to `/api/v1/...`:

```jsonc
{"kind": "promptempo.profile", "v": 1, "to": "https://promptempo.com", "issued": "2026-12-17T15:04:05+00:00", ...,
 "signature": {"alg": "ed25519", "public_key": "...", "key": "pt-XXXX-XXXX-XXXX-XXXX", "sig": "..."}}
```

Every request is a `POST` with `Content-Type: application/json`, also the ones that only look something up. The answer is a JSON object. Anything but status 200 is a refusal, with the reason in `error`. Documents more than a day old are refused, and so are ones made for another site: `to` is the scheme and host the app is talking to, with the port if it isn't the usual one. So a site you sign in to can't pass your requests on to a different one. There's no password or token to steal from the computer.

**Binary values** are base64url without padding, everywhere in this document (`b64u`).

**Canonical JSON** is what gets signed, and what's bound to encrypted data:

- keys sorted by code point, at every level
- no spaces: `,` and `:` as separators
- UTF-8, with characters written as they are and not as `\u` escapes, except the ones JSON has to escape
- a whole-number float below 2^53 is written as an integer: `34`, not `34.0`. JavaScript does that by itself, Python doesn't
- other numbers in their shortest form that reads back the same

**The signature** is Ed25519 over the canonical JSON of the document without its `signature` field.

| Field | Is |
|---|---|
| `alg` | `ed25519` |
| `public_key` | the 32-byte public key |
| `sig` | the 64-byte signature |
| `key` | a short code for people: `pt-`, then the first 16 characters of the base32 of SHA-256 of the public key, in groups of four. The app refuses a signature whose `key` doesn't fit its `public_key` |

The app has two such keys: one for the site (`leaderboard`), and one for stat cards (`device`), so a public handle can't be matched to somebody's cards.

## Signing in

`pt login` uses the OAuth device flow (RFC 8628), with `/api/auth/device/code` and `/api/auth/device/token` as the addresses and JSON both ways. It shows a code and opens the browser, where the person signs in and confirms the same code. The short-lived token is used once, to add the computer's public key to the account, and is then thrown away.

The first computer is in right away. Every other one waits until a computer that's already in approves its code. So a stolen sign-in alone can't publish as somebody. If every approved computer is gone, the person removes them on the site, and the next one counts as the first.

| Path | Signed by | Does |
|---|---|---|
| `/devices` | the new computer, with the token | add it. Answers `approved` and its `code` |
| `/devices/list`, `/devices/remove` | any computer on the account | list them, or take this one off |
| `/devices/approve` | an approved one | let another in |
| `/profiles`, `/profiles/delete` | an approved one | publish, or take down |
| `/company`, `/usage`, `/vault` | an approved one | company workspaces |

A code is the short code above without its `pt-`: the first 80 bits of SHA-256 of the public key, in base32. The token goes in an `Authorization: Bearer` header, only with the request to `/devices`. The app refuses to open a sign-in page that isn't on the server it's talking to.

## Encrypted workspaces

All keys are made on people's own computers.

| Key | Kind | Who has the private half |
|---|---|---|
| Company key | X25519 | Admins and execs who were let in. The site stores copies, each locked to one of their computers |
| View key | X25519 | One computer each |
| Employee key | Ed25519 | One employee. The text they're given (`ptk_...`) also holds the company's public key, so the site can't swap in its own |

**Sending.** For each day, the employee's computer signs the rows with the employee key, then encrypts them to the company's public key. The company, employee key and day are bound in, so a blob can't be moved to another day or person. Contents are padded to hide their exact size.

**Opening.** An admin's computer unlocks its copy of the company key, opens each day, and checks the signature against an employee key that an admin really made. Anything else is left out and counted.

**Letting an admin in.** They read their computer's code aloud to somebody who already has access, who then locks a copy of the company key to it.

**What colleagues see.** Off unless the rules say otherwise.

1. With each day, an employee's computer also sends its own public key and how much its owner agreed to show colleagues. Both are inside the encrypted part, so the admin learns them from the employee and not from the site.
2. An admin's computer opens the numbers, and keeps only the people who agreed and the fields the rules allow.
3. It makes a new random key, encrypts the list with it, and locks that key separately to each employee's computer. The company key takes part in this, so employees can tell that the list came from the company.
4. Employees' apps fetch it, weekly if they send automatically, and open it. An older list than the last one seen is refused.

Every list has a new key, so somebody who left can't open the next one.

**Without the internet.** An admin can download all locked days from the company page, and open them with `pt org report --from FILE` on a computer that's offline.

This hasn't had an outside security audit.

## The encryption, byte by byte

X25519, Ed25519, HKDF-SHA256 and AES-256-GCM, from the `cryptography` package. `‖` joins bytes. A company's id is 12 bytes, written as 16 characters of `b64u`. Public keys are the raw 32 bytes.

### Locking something for one key

Makes a new X25519 key pair each time, called `once` here. Its private half is thrown away afterwards.

```
secret = X25519(once, recipient)
key    = HKDF-SHA256(secret, salt = once_public ‖ recipient_public, info = "promptempo seal v1", length = 32)
blob   = b64u(once_public ‖ AES-256-GCM(key, nonce = 12 zero bytes, data, associated data = canonical(about)))
```

The nonce can be fixed because each key is used for one message only. The 16-byte GCM tag is at the end. `about` is a JSON list of strings that says what the blob is. Opening it as anything else fails.

### Locking something and vouching for it

As above, with the sender's own key mixed in, so whoever opens it can tell who it's from:

```
secret = X25519(once, recipient) ‖ X25519(sender, recipient)
salt   = once_public ‖ recipient_public ‖ sender_public
info   = "promptempo from v1"
```

An X25519 result of all zeros is refused in both forms.

### What's locked, and with which `about`

| What | Locked for | `about` | Contents |
|---|---|---|---|
| A day | the company key | `["promptempo.day", company, employee_public, day]` | see below |
| The company key | one view key | `["promptempo.company-key", company, company_public]` | the 32 bytes of the private key |
| The key of a colleagues' list | one view key, vouched for by the company key | `["promptempo.board-key", company, made, b64u(SHA-256(blob of the list, as text))]` | 32 random bytes |
| A colleagues' list | that random key, directly: no key exchange, 12 zero bytes as nonce, and `b64u` of only the ciphertext | `["promptempo.board", company, made]` | JSON `{company, since, to, level, people}` |
| A name | the company's private key, see below | `["promptempo.label", company, employee_public]` | JSON `{"name", "team"}` |

`day` is `YYYY-MM-DD`. `made` is the time the list was made, as ISO 8601 in UTC, and is sent next to it.

**Padding.** The JSON of days and lists gets spaces at the end until its length is a multiple of 1,024 bytes.

**A day** holds `{company, day, device, issued, rows, reader, team, sig}`. `device` is the computer's public signing key, `reader` its view key, `team` what its owner agreed to show colleagues (`off`, `totals` or `tools`). `sig` is the employee key's signature over the canonical JSON of everything else. A row is `{day, tool, model, cost, responses, prompts, calls, input, output, cache_read, cache_write}`, and `edits` and `minutes` if the rules ask for them. The reader checks the signature, that `company` and `day` are the ones asked for, and every number. For the same key, computer and day, the latest `issued` counts.

**A name** is locked with `HKDF-SHA256(company_private, salt = none, info = "promptempo names v1", length = 32)`, which is used many times. So it has a random 12-byte nonce in front: `b64u(nonce ‖ AES-256-GCM(key, nonce, data, canonical(about)))`. Only an admin can make one that opens. An employee key without one is ignored, so the site can't add employees of its own.

### The employee key as text

```
"ptk_" + b64u(company id, 12 bytes ‖ company_public, 32 ‖ Ed25519 seed, 32 ‖ the first 4 bytes of SHA-256 of those 76)
```

Requests that need it carry a proof that this computer holds the key:

```jsonc
"proof": {"key": employee_public, "sig": Ed25519(canonical({"kind": "promptempo.key", "company": ..., "device": the signing key of this computer, "issued": the same as in the request}))}
```

### What the app refuses

A server can be wrong, or somebody else's. The app sends nothing, and says why, if

- the workspace isn't the one the employee key is for, or isn't encrypted any more
- the rules would show, keep or collect more than the person agreed to on this computer, whatever version number the server gives
- the company's public key isn't the one this computer agreed on. An admin has to compare the new code with a person first
- a list of colleagues is older than the last one seen
- an address isn't `https` (plain `http` only for this same computer), or it redirects to another site

## What the site can see in an encrypted workspace

The names people joined with, their roles, which days they sent something for, when it arrived, and roughly how big it was. Not the numbers, tools, models, teams, or what's on the colleagues' list.

If every computer that can open the company key is lost, the stored numbers can't be recovered by anybody.
