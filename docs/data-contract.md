# Dashboard data contract (v1)

The collector (`promptempo.analysis.report.build`) produces one JSON payload. Every front end (web app, TUI,
posters) reads only this. Lookup values (tools, models, projects…) are sent once and referenced
by **index** in compact rows. Days are local calendar days; `d` below is an index into `days`.

## How the web app gets it

| Mode | How | Mutations available |
|------|-----|---------------------|
| static (`pt export html`) | `window.__PT_DATA__` is set by an inline script injected at the `<!--PT_DATA-->` marker in `index.html`; `window.__PT_MODE__ = "static"` | none |
| live (`pt ui`) | `GET /api/data`, with header `X-PT-Token: <token>`; the token arrives once as `?token=` in the URL (store it in sessionStorage, then strip it from the URL). `window.__PT_MODE__` unset | everything in the API table |

### Live API (local server, 127.0.0.1 only; every `/api/*` call needs `X-PT-Token`)

| Method & path | Body / query | Returns |
|---|---|---|
| `GET /api/data` | | the payload |
| `POST /api/collect` | `{}` | run summary (`run, files_seen, files_read, new_usage, new_msgs, new_calls, new_sessions, new_cost, total_cost, error`) — then refetch `/api/data` |
| `POST /api/config` | `{"key": "privacy.store_titles", "value": false}` | `{"ok": true, "config": {...}, "scrubbed": {...}}`. Only the on and off switches under `privacy` and `share.include`; 400 for any other setting |
| `GET /api/poster/templates` | | `[{"id", "name", "description", "width", "height"}]` |
| `GET /api/poster` | `template`, `range` or `from, to` (YYYY-MM-DD), `theme` (light/dark), `tools` (comma ids, optional), `handle` (optional) | `image/png` |
| `GET /api/insights` | `from, to` (YYYY-MM-DD) | one `insights` object (below) for that range |
| `POST /api/accounts` | `{"id", ...}` plus any of `name` (text or null), `plan_usd_month` (number or null), `share`, `sync` (booleans) | `{"ok": true, "accounts": [...]}`; 400 for an unknown id, an unknown field or a wrong type |
| `GET /api/share/kit` | `range` (`7d`, `30d`, `2026`, `all`), or `from, to` | `{"text", "url", "links": {network: url}}` |
| `GET /api/publish` | `handle, crew, real_name=1` (all optional) | a look at what publishing would show: `{"handle", "site", "type", "level", "cost", "tokens", "prompts", "also": [], "left_out": [], "parts": []}`, or `{"personal": why}` if the handle gives your name away. Nothing is sent |
| `POST /api/publish` | `{"handle", "agreed": parts, "real_name": false}` | `{"url", "rank", "of"}`. 400 without `agreed`, or if the profile holds a kind of data that isn't in it |
| `POST /api/unpublish` | `{}` | `{"deleted", "handle"}` |
| `POST /api/login` | `{"server"}` (empty: the usual one) | starts signing in and opens a browser tab: `{"state": "waiting", "code", "link"}` |
| `GET /api/login` | | `{"state": "none" / "starting" / "waiting" / "done" / "failed", "approved", "error"}` |
| `GET /api/account` | | `{"mode", "server", "site", "signed_in", "org": {"id", "name", "role", "status", ...} or null, "company_key", "sync": {...}, "published", "key"}` |
| `GET /api/update` | | `{"version", "state", "text", "command", "can_install", "newest"}`. `state` is `unreleased`, `offline`, `ready`, `newer`, `current` or `installed`. Asks nobody |
| `POST /api/update` | `{}` | the same, after asking PyPI for the newest version. Needs to be online |
| `POST /api/update/install` | `{}` | the same, after installing the version the last look found. 400 if there was none, or if the body names anything |
| `POST /api/sync` | `{"dry_run": true}` | `{"ok", "dry_run", "records", "detail": {"company", "days", "rows", "from", "to", "encrypted"}}` |

## Payload

```jsonc
{
  "contract": 1,
  "app": {"name": "promptempo", "display": "Promptempo", "version": "0.1.0", "tagline": "..."},
  "generated": "2026-06-30 12:00", "generated_ts": 1782820800.0, "today": "2026-06-30",
  "device": "laptop",                         // this machine's label

  "tools":   [{"id": "claude-code", "name": "Claude Code", "vendor": "Anthropic",
               "token_data": true, "experimental": false, "slot": 0}],   // slot = fixed color slot 0..7
  "devices": ["laptop", "desktop"],
  "days":    ["2026-01-01", ..., "2026-06-30"],   // every day from the first record to today

  // priced usage, aggregated per (day, tool, model, project, auth, device)
  "facts":  [[d, tool, model, project, auth, device,
              cost, responses, input_tok, output_tok, cache_read_tok, cache_write_tok,
              cost_input, cost_output, cost_cache_read, cost_cache_write]],

  // per (day, hour 0-23, tool, device): all tools, including chat-only ones
  "hourly": [[d, hour, tool, device, cost, responses, output_tok, prompts, replies, prompt_chars]],

  // tool calls the agents made, per (day, tool, name)
  "calls":  [[d, tool, name, count]],

  "names":    ["Bash", "Read", ...],             // tool-call names
  "projects": ["Promptempo", "~ (home)", ...],
  "auths":    ["claude.ai · 0123456789ab", "API key · ba9876543210", "Not recorded", ...],
  "models":   [{"id": "claude-opus-5-5", "label": "Opus 5.5", "tool": 0, "priced": "claude-opus-5-5 · litellm"}],

  // every session/chat, sorted by cost desc; the array index is the session's id in the app
  "sessions": [{"tool": 0, "sid": "uuid", "device": 0, "title": "...", "project": "Foo", "path": "/home/me/Foo" | null,
                "auth": "Not recorded", "acct": 0,        // index into accounts
                "first": "2026-06-01 09:00", "last": "2026-06-02 11:00",
                "firstd": "2026-06-01", "lastd": "2026-06-02", "hours": 26.0,
                "n": 100, "prompts": 10, "replies": 110, "tc": 90, "cost": 12.5,
                "enc": false,            // encrypted chat (no times/content readable)
                "gone": false,           // its file isn't there any more; numbers kept
                "calls": [[name, count], ...]}],   // top 12 tool-call names in this session

  // one row per priced response, for session detail timelines
  // seconds keep their milliseconds. Two more values follow when they aren't zero: the 1-hour part of the
  // cache writes, then 1 for a fast-mode response
  "session_usage": [[session, ts_epoch_seconds, model, input_tok, output_tok, cache_read_tok, cache_write_tok, cost]],

  // every prompt you typed: when, and how long it was (null when lengths aren't stored). Never the text
  "prompts": [[session, ts, characters]],
  // tool calls by session, day, model and account (-1 when unknown). A call belongs to the model that answered
  // last before it. edits counts the calls that change a file
  "session_calls": [[session, d, model, account, calls, edits]],
  // sessions that changed sign-in on the way; every other session keeps sessions[].acct
  "account_changes": [[session, from_ts, account]],
  // list prices for "what if", in dollars per million tokens. rates[g] applies when a response's whole input is
  // over g of the edges: [input, output, cache read, 5-minute cache write, 1-hour cache write]. fast multiplies them
  "what_if": {"edges": [100000], "fast": 2.0, "models": [{"id": "claude-opus-5-5", "label": "Opus 5.5", "rates": [[4, 20, 0.2, 5, 8], ...]}]},
  // stretches an agent kept going with no prompt from you, 2 minutes or longer
  "unattended": [[session, start_ts, seconds]],

  // sign-ins found in the usage; cost_30d covers today and the 29 days before. share is on unless turned off,
  // sync (count for a company workspace) is off unless turned on
  "accounts": [{"id": "acct:0123456789ab", "label": "Work", "named": true, "tools": ["claude-code"], "sessions": 5, "tokens": 1000000,
                "cost": 20.0, "cost_30d": 10.0, "last": 1782..., "plan_usd_month": 100, "share": true, "sync": true}],

  // type, level, quests, badges and records; the same numbers `pt me` prints. "month" is the last 30 days.
  // period, persona, traits, records and equivalents follow the range; everything else is all-time.
  "insights": {"all": {"period": {...}, "persona": {...} | null, "traits": [...], "records": [...], "equivalents": {...},
                       "level": {...}, "quests": {...}, "closest": [family ids], "streak": {...}, "achievements": [...],
                       "badges": 10, "badges_total": 76, "since": "2026-01-01", "tools_used": [...], "plan": {...} | null},
               "month": {...}},
  "types": [{"code": "NTAM", "name": "Ghost Shift", "line": "...", "icon": "ghost"}],       // all 16
  "game":  {"axes": [{"id", "hi", "lo", "cut", "max", "hi_name", "lo_name", "what", "hi_icon", "lo_icon"}],
            "ranks": [{"level": 1, "name": "Spark", "at": 0, "icon": "zap", "color": "#a06a5c"}], "tiers": ["Bronze", ...],
            "min_prompts": 20,             // fewer than this in a range: no type
            "idle": 600,                   // a gap longer than this (seconds) ends a run
            "night_hours": [21, 22, ...],  // hours the clock axis counts as night
            "long_session": 20},           // prompts that make a session long, for the pace axis

  "runs": [{"id": 12, "at": "2026-06-30 11:30", "ts": 1782..., "dur": 1.0, "device": "...", "seen": 100, "read": 2,
            "skipped": 98, "missing": 0, "bytes": 1000000, "nu": 20, "nm": 25, "ns": 0, "nc": 15,
            "cost": 1.5, "total": 100.0, "tools": {"0": 1.5}, "err": false}],     // newest first

  "coverage": [{"tool": 0, "sessions": 10, "msgs": 1200, "usage": 1000, "calls": 900, "files": 12, "missing": 1}],

  // what each adapter looked for on this machine
  "sources": [{"tool": "codex", "name": "Codex CLI", "found": false, "experimental": true, "token_data": true, "note": "",
               "roots": [{"path": "/home/me/.codex", "exists": false, "files": 0, "device": null, "label": "default"}]}],

  "pricing": {"status": {"litellm": "fetched 2000 models"},
              "unpriced": [["model-id", count]],
              "models": [{"model": "claude-opus-5-5", "tool": 0, "key": "claude-opus-5-5", "how": "exact",
                          "source": "litellm", "input": 4, "output": 20, "cache_read": 0.2}],
              "endpoints": [{"name": "litellm", "url": "...", "format": "litellm", "enabled": true}],
              "overrides": {}},
  "privacy": {"store_titles": true, "store_projects": true, "store_project_paths": true,
              "store_prompt_lengths": true, "store_tool_names": true, "store_auth_fingerprints": true},
  "share":   {"handle": null, "endpoint": null, "include": {...}},
  "account": {"mode": "local", "server": null, "since": null, "org": null},
  "sync":    {"enabled": false, "last": null},
  "storage": {"db": "/path/promptempo.db", "db_size": 1000000, "config": "/path/config.json", "data_dir": "/path"}
}
```

## Adding a page to the web app

Write the component in `web/src/pages/`, then add one line to `PAGES` in `web/src/pages/index.tsx`:

```tsx
{ path: "/cloud", label: "Cloud", icon: "server", element: <Cloud />, filters: [] },
```

The sidebar, route, window title and filter bar follow from it. `filters` lists what the page reacts to:
`"range"`, `"metric"`, `"tools"`; an empty list hides the bar. `icon` is a name in
`src/promptempo/data/icons.json`. `gap: true` starts a new block in the sidebar and `detail` adds a page
below it, like a single session. Pages that need the local server check `live` from `useData()` and show
`<StaticNote />` in an export.

Notes for front ends
- A tool with `token_data: false` (Cursor, VS Code Copilot, Windsurf) has sessions, prompts and replies but no cost.
- `hourly` is the source for prompts/responses/output-token metrics by day and hour; `facts` for cost
  breakdowns by model/project/auth and token types.
- `insights` and the profile at the top of Overview cover every tool and device, whatever the filters say.
- Costs are "API-equivalent": what the usage would cost at list API prices.
