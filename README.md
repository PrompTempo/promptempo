# Promptempo

Track and brag your AI usage. Promptempo reads the logs your AI coding tools already keep, and works out what it all would have cost at API prices.

> My $200/month subscription gave me $3,000 of API value

That sentence, with your numbers, is what it's for. Around it: a dashboard, a vibe type, badges, levels, and a picture of your year.

- **Offline first.** It never touches the network until you run `pt online`. The whole report works without an account.
- **You can check all of it.** The app is free software. One command shows exactly what would be sent, and another shows what was.
- **End-to-end encryption for companies.** In an encrypted workspace the company holds the keys, and the server can't read the numbers it stores.
- **Little is kept, and you can turn it off.** Of API keys and account ids it keeps short hashes, to tell accounts apart. [One table](https://github.com/PrompTempo/promptempo/blob/HEAD/docs/guide/privacy.md#what-it-keeps-and-why) says what each kind of personal data is for, where it can go and how to turn it off.

## Install

```bash
uv tool install promptempo     # or: pipx install promptempo
pt ui                          # read your logs and open the dashboard
```

Or with pip, in a virtual environment: `pip install promptempo`. It needs Python 3.10 or newer and no sudo.

`pt update` looks for a newer version and asks before installing it. Offline, it shows the command instead.

**From the source code:** `./scripts/install.sh` on Linux and macOS, `powershell -ExecutionPolicy Bypass -File scripts\install.ps1` on Windows. Run it again to update. With `--uninstall` (`-Uninstall` on Windows) it removes the app and keeps your numbers.

## Your year in one picture

```bash
pt wrapped --plan 200 --open          # what you pay a month. Add --story for a tall one
```

It's made on your computer and sent nowhere.

## What goes online

Nothing, until you run `pt online` or press Go online on the Share page. After that:

| | When |
|---|---|
| Download the public price list | Once a day |
| `pt update`, or Check for updates in the dashboard: asks PyPI for the newest version | When you ask for it |
| `pt login`, `pt publish`, `pt org`, `pt sync`, and the same on the Share page | When you ask for it |
| Refresh your profile, or send to your company | On a schedule, only if you turn it on |

**Publishing** is a separate step. `pt publish --dry-run` prints the exact document. `pt publish` shows you what's in it and needs a typed `yes`, with no flag to skip that. The Share page of the dashboard does the same with a button: it lists what will be public, and sends nothing until you press yes. It holds totals per month and period, tokens by kind, tools, models, your vibe type and badges, and the hours and weekdays you prompt. It has no field for a name, email, prompt, title, project or path. A profile that updates itself stops if it would hold a new kind of data, until you agree to it.

**New computers** have to be let in from one you already use: `pt devices approve CODE`.

**Prices without the internet.** The app comes with the prices of about 240 models from the companies that make them, so most work offline. For newer ones, download [LiteLLM's price list](https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json) on any computer, bring it over, and run `pt prices import FILE`. Costs are worked out again for your whole history. The file can also be in Promptempo's own format, in dollars per million tokens:

```json
{"models": {"my-model": {"input": 3, "output": 15, "cache_read": 0.3}}}
```

Your numbers are self-reported. A signature proves which computer sent them, not that they're true.

## Commands

| | |
|---|---|
| `pt`, `pt ui`, `pt tui` | a summary, the dashboard, or the terminal app |
| `pt me`, `pt wrapped`, `pt flex`, `pt poster` | your type and badges, and things to show off |
| `pt stats`, `pt sessions`, `pt models`, `pt sql` | the details. `pt stats --month 2026-11` goes day by day |
| `pt prices`, `pt prices update\|import\|set` | what each model costs |
| `pt accounts` | name your AI accounts, set what you pay, keep one out of sharing |
| `pt export html\|json\|csv` | take your numbers with you |
| `pt online`, `pt offline`, `pt privacy` | what's allowed, what's stored, and what was sent |
| `pt login`, `pt devices`, `pt publish`, `pt unpublish` | the public leaderboard |
| `pt org`, `pt sync` | a company workspace |
| `pt setup` | the optional Claude Code hook, and collecting on a schedule |
| `pt sources`, `pt doctor`, `pt update` | what was found, an install check, and a newer version |

The [guide](https://github.com/PrompTempo/promptempo/blob/HEAD/docs/guide/README.md) explains every vibe type, level, badge and quest.

## Tools it reads

| | Tools |
|---|---|
| Checked on real logs | Claude Code, Antigravity |
| Checked on real logs, chats only because they keep no token counts | Cursor, VS Code Copilot, Windsurf |
| Written from the file format, not tried on real logs yet | Codex CLI, Gemini CLI, opencode, Cline, Roo Code, Kilo Code, Copilot CLI, Qwen Code, Amp, Factory Droid, Goose, Crush (chats only), Kimi Code, Pi, OpenClaw, Aider, Continue, Zed |

If one is wrong for you, `pt sources` shows where it looked. Promptempo keeps your history when a tool deletes its logs.

## For companies

Who used how much, with which tools, compared with the time before. An owner runs `pt org lock` to make the company key on their own computer, and hands each employee a key. Days are signed and encrypted before they leave, and admins open them on their own computer.

- Employees read the rules and agree on their own computer before anything is sent. If the rules change to show more, they're asked again.
- `pt org board` shows colleagues a leaderboard, if the rules allow it. An admin's computer makes it and locks it again for each employee.
- `pt org report --from FILE` opens a downloaded copy without the internet, so you don't have to trust the server with anything.

How it works in detail: [docs/protocol.md](https://github.com/PrompTempo/promptempo/blob/HEAD/docs/protocol.md).

## Check it yourself

1. **What can reach the network:** only `src/promptempo/net.py`. Three files use it: `src/promptempo/cloud/client.py`, `src/promptempo/analysis/pricing.py` and `src/promptempo/setup/updates.py`. A test fails if another one does, or imports what it takes (`tests/test_package.py`).
2. **What a profile holds:** `src/promptempo/share/profile.py`, or `pt publish --dry-run`.
3. **What was sent from your computer:** `pt privacy log` has the latest requests that carried something of yours.
4. **The encryption:** `src/promptempo/cloud/vault.py`.
5. **The Claude Code hook:** `src/promptempo/hooks/claude_session_start.py` says at the top what it reads and writes. It's optional, and `pt setup` asks before adding it.

## Development

```bash
uv venv && uv pip install -e ".[dev]"
.venv/bin/python -m pytest                # made-up logs only, never your real data
cd web && npm install && npm run build    # the dashboard
```

Your numbers live in one folder, which `pt doctor` shows. Set `PROMPTEMPO_HOME` to use another.

## License

Copyright (c) 2026 Amol Venkataraman. Promptempo is free software under the [GNU Lesser General Public License](https://github.com/PrompTempo/promptempo/blob/HEAD/LICENSE.md), version 3 or later. You can use, change and share it, including at work.

**Commercial license.** If the LGPL doesn't fit, for example to ship a changed version without publishing your changes, or because you need a warranty or support, a commercial license is available from the copyright holder. Until one is signed, the LGPL applies.

**Contributing.** Because the app is also offered commercially, contributions can only be accepted from people who agree that their work may be released under both.
