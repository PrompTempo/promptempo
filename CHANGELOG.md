# Changelog

Versions are numbered `major.minor.patch`. A new minor version can change commands or files, a patch only fixes things.

## Not released yet

- Adds prices for Claude Opus 5.6 and Sonnet 5.6, which showed as $0.
- Counts Cline 4, Kilo Code 7 and the Continue CLI, which showed as $0 because they moved their logs or changed the format.
- Counts what Claude Code, Copilot CLI and Qwen Code do in the background, such as summing up a long chat.
- Counts a copied (forked) session once in opencode and Kimi Code. Rows an earlier version already counted twice stay.
- Counts only prompts you typed in Claude Code, Codex, Crush, Gemini CLI, Goose and opencode.
- Factory Droid: splits a session by model, and prices models you use with your own key.
- Roo Code: no longer counts cached input twice.
- Reads the logs of OpenClaw 2026.9.2 and of the Antigravity CLI, and the cost VS Code Copilot now saves with a chat.
- Windows: looks for opencode and Kilo Code in the folder they really use.

- Counts what Claude Code still knows about sessions whose logs it deleted: your prompts, and the tokens of the last session in each folder. This can raise your totals, also the ones you publish.
- `pt config set sources.estimate_deleted true` estimates what the rest of those sessions cost. Estimates are never published or sent to a company.

## 0.1.0

The first release.

- Reads the logs of 23 AI coding tools on your computer and works out what the usage would cost at API prices.
- Shows it in a dashboard (`pt ui`), in the terminal (`pt`, `pt tui`), and as exports to HTML, CSV and JSON.
- Gives you a vibe type, levels, badges and weekly quests (`pt me`), and pictures to post (`pt wrapped`, `pt flex`, `pt poster`).
- Comes with prices for about 240 models, so most costs work without the internet.
- Publishes a profile to a leaderboard, only after you've seen what's in it and said yes.
- Sends end-to-end encrypted numbers to a company workspace, if you join one.
- Looks for a newer version when you ask (`pt update`).
