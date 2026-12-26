<!-- Written by scripts/build_docs.py. Change the code or that script, not this file. -->

# How it's counted

## API value

For every model response, Promptempo takes the tokens the tool logged and multiplies them by the provider's list price: input, output, cache reads and cache writes each at their own rate. Prices come from a bundled list, a public list refreshed daily once you're online, and any you set with `pt prices`.

It answers "what would this have cost on the API?" On a subscription that isn't your bill. Set what you pay and `pt me` shows how many times over you're getting it back:

```
pt config set insights.plan_usd_month 200     # everything together
pt accounts 1 --plan 100                      # or per account
```

If a model has no list price but the tool logged its own cost, that figure is used. If there's neither, the usage counts as $0 and shows up under `pt prices`.

Claude Code deletes its logs after 30 days by default. Prompts from before that are still counted, from its prompt history. What they cost can only be estimated, from its own daily token totals. That's off until you ask for it, and an estimate is never published or sent to a company:

```
pt config set sources.estimate_deleted true
```

## Terms

| Term | Means |
| --- | --- |
| Prompt | A message you typed. Commands, tool results and messages between agents are left out |
| Response | One reply from a model. One prompt often leads to dozens |
| Tool call | An agent used a tool: read, edit, run, search |
| Session | One conversation, however often you come back to it |
| Active day | A local calendar day with at least one prompt or response |
| Streak | Active days in a row. Today doesn't break it until it's over |
| Unattended run | Time an agent kept responding with no prompt from you. A gap over 10 minutes ends it |
| At once | Sessions that each produced a response in the same five minutes |
| Agent hours | Time between responses, added up over all sessions, leaving out gaps over 10 minutes. It can pass 24 hours a day |
| Cache hit rate | Share of input tokens read from cache, which costs far less |

## The dial

The round chart on your card is a 24-hour clock with midnight at the top. Each ring is a weekday, Monday innermost. Stronger color means more prompts in that hour.

## Supported tools

| Tool | Made by | API value | Checked against |
| --- | --- | --- | --- |
| Claude Code | Anthropic | Yes | Real logs |
| Antigravity | Google | Yes | Real logs |
| Codex CLI | OpenAI | Yes | Sample files only |
| Cursor | Anysphere | No tokens recorded | Real logs |
| Gemini CLI | Google | Yes | Sample files only |
| VS Code Copilot | GitHub | No tokens recorded | Real logs |
| Windsurf | Cognition | No tokens recorded | Real logs |
| opencode | SST | Yes | Sample files only |
| Cline | Cline | Yes | Sample files only |
| Roo Code | Roo | Yes | Sample files only |
| Kilo Code | Kilo | Yes | Sample files only |
| Copilot CLI | GitHub | Yes | Sample files only |
| Qwen Code | Alibaba | Yes | Sample files only |
| Amp | Sourcegraph | Yes | Sample files only |
| Factory Droid | Factory | Yes | Sample files only |
| Goose | Block | Yes | Sample files only |
| Crush | Charm | No tokens recorded | Sample files only |
| Kimi Code | Moonshot AI | Yes | Sample files only |
| Pi | Earendil | Yes | Sample files only |
| OpenClaw | OpenClaw | Yes | Sample files only |
| Aider | Aider | Yes | Sample files only |
| Continue | Continue | Yes | Sample files only |
| Zed | Zed Industries | Yes | Sample files only |

"Sample files only" means the reader was written from the tool's documented format and tested on made-up logs. If its numbers look off, please report it.

Tools delete old logs. Promptempo keeps the numbers it has already read, so collect now and then: `pt setup --schedule` does it for you.
