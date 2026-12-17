<!-- Written by scripts/build_docs.py. Change the code or that script, not this file. -->

# Privacy

## On your computer

Promptempo reads the logs your AI tools already keep, and writes numbers into a database in its own folder. `pt doctor` shows where that is. On macOS and Linux only you can read it; on Windows it's in your own user folder. It isn't encrypted, so it's as safe as your other files.

It's offline until you run `pt online`. After that it downloads public prices once a day, or tries again with the next collection if that didn't work, and the rest only happens when you ask. Nothing is uploaded unless you run `pt publish`, turn on `share.auto_publish`, or join a company workspace and send to it. `pt privacy log` shows the latest requests that carried something of yours.

## What it keeps, and why

| What | What it's for | What's kept on your computer | Where it can go | Turning it off |
| --- | --- | --- | --- | --- |
| API keys, tokens and account ids of your AI tools | Telling accounts apart, so you see the value of each and can split work from personal use | The first 12 characters of a SHA-256 hash, the kind of sign-in, and the name of a second settings folder, like `claude-work` | Files you make with `pt export` | `pt privacy set auth_fingerprints off` |
| Names and plan prices you give accounts | Recognizing them | What you type | Files you make with `pt export` | Don't name them |
| Your user name, home folder, git name and email, and the names and email of your Claude account | Warning you when a public handle gives away who you are | Nothing. They're read when you pick a handle, compared and forgotten | Nowhere | Don't publish |
| This computer's name | Telling several computers apart | The name | Files you make with `pt export` | `pt config set device.name laptop` puts another in its place |
| Project names and folders | API value per project, and search | Both | Files you make with `pt export`. Elsewhere only how many projects there were, as a badge | `pt privacy set projects off`, `pt privacy set project_paths off` |
| Session titles | Finding a session again | The title. Where a tool has none, the first line of the first prompt, up to 60 characters | Files you make with `pt export` | `pt privacy set titles off` |
| Prompts and replies | Streaks, your hours, the vibe type, how long agents run alone | When, and how many characters a prompt had. Never the text, except for such a title | Added up: per weekday and hour on a profile, per day for a company. One by one in files you make with `pt export` | `pt privacy set prompt_lengths off`. The times stay, because everything is counted by them |
| Tools and MCP servers agents used | Which ones, and how often | Their names, never what they were used on | Files you make with `pt export`. Elsewhere only how many calls | `pt privacy set tool_names off` |
| Git | A project's name where Antigravity gives no folder | The repository's owner and name, from its GitHub address | Like a project's name | Like a project's name |
| Log files that were read | Not reading them twice | Size, date, and hashes of the path and of the ids in it | Nowhere | `pt privacy wipe` |
| Promptempo's own keys | Signing what you send, and opening a company's numbers if you're an admin | Files in the folder `keys`, without a password | Only the public halves | `pt logout`, then `pt privacy wipe` |
| Copies of what you sent | `pt privacy log` | The latest requests, readable, up to about 4 MB | Nowhere | `pt privacy wipe` |

Turning something off also removes what was kept of it. What you set for an account yourself, like its name or that it's hidden, stays in your settings under the same short hash, so it's still hidden if you turn the hashes on again. While they're off, a tool with a hidden account isn't shared at all. `pt privacy preset private` turns off titles, project names and folders at once, and `pt privacy set keep_names_days 30` forgets them after 30 days.

**What a hash does.** API keys, tokens and account ids are long and random, so their hash can't be turned back into them. Somebody who already has the key or the id could check that it's the same one. The name of an AWS profile or a Google Cloud project is easier to guess, and whoever guesses it could confirm it. The same goes for projects whose names you turned off: they show as `project-` and a short hash.

**What could go wrong.** Somebody who can read the files in your user account can read this database, as they can your AI tools' own logs, which hold far more. A file made with `pt export` holds what the dashboard shows, so look at it before you pass it on. On a profile, people who know that the handle is yours learn which hours you keep and how much you use.

## In a company workspace

Joining shows the company's rules first, and nothing about your usage is sent before you agree. Your company gets the name you type when you join, and for each day: the tool, the model, API value, tokens, and the number of responses, prompts and tool calls. If its rules say so, also how many edits agents made and for how many minutes they ran. Models that aren't publicly known are called "Other".

It never gets the time of day, prompts, titles, projects, folders, the name of your computer, or which account it was. Only accounts you marked for work count (`pt accounts 1 --sync yes`). In an encrypted workspace the site can't read the numbers either, only people your company gave access to.

Those numbers still show on which days somebody used AI and how much. `pt sync --dry-run -v` prints them before you send anything, and `pt org leave` ends it.

## On a leaderboard

| Public | Never sent |
| --- | --- |
| The handle and crew you choose | Your name, email address or accounts |
| Totals for 7 days, 30 days, all time and each month | Computer names, folder paths, project names |
| Vibe type, level, badges, streaks, best records | Session titles, prompts, replies |
| Share of spend per tool and per model | Names of models that aren't publicly known: they show as "Other" |
| Hours and weekdays you prompt, on a 0 to 9 scale, from the last year | Exact times, your time zone |
| The month you started | The date you started |
| How many computers, and the kind you picked for each | Anything that identifies one |

See the exact document before you send it, and leave parts out:

```
pt publish --dry-run
pt config set share.include.cost false       # also hides your level
pt config set share.include.hours false      # no dial
pt config set share.include.tools false
pt config set share.include.models false
pt config set share.include.months false
```

`pt publish` needs a typed `yes`, and the Share page of the dashboard shows what will be public before its yes button. If a later version would send a new kind of data, a profile that updates itself stops until you agree again.

The day-by-day activity calendar is off unless you turn it on with `share.include.calendar`.

**Handles.** If the handle or crew you pick matches your computer's user name, your git name or your Claude account, Promptempo stops and says so. `--real-name` overrides it. The comparison happens on your computer.

## Signing in to the leaderboard

You sign in with an 8-letter code sent by email, or with GitHub. The site stores your email address and, if you use GitHub, your account number, username and main address there. They're private: nothing on your profile, the leaderboard or a company's pages shows them.

Nothing that identifies you is ever sold. The site's owner may sell usage statistics added up across many people, like how popular a model is. They never include names, addresses, GitHub accounts, handles or any single person's or company's numbers, and at least 20 people are behind each number. Implausible profiles are left out, and encrypted company numbers can't be part of them. Companies on the paid plan are left out completely. Personal use you don't publish is never counted, and deleting your profile takes it out of all later statistics. The full policy is on the site under Privacy.

IP addresses are used only to slow down abuse, as hashes that change daily. The hosting provider still handles the raw requests, as with any website.

On your account page you can download everything stored about you, and delete it. Deleting is immediate, and backups are gone after 30 days. Hours and weekdays are deleted a year after you last sent them.

## Several accounts

`pt accounts` lists every AI account found on your computer. Each can have a name, a plan price, and its own choice about being shared:

```
pt accounts                      # list them
pt accounts 2 --name Work        # the name is never sent
pt accounts 2 --share no         # leave it out of profiles, cards and badges
```

A session that touched a hidden account is left out completely. Some sessions have no account on record. They're listed separately and count until you exclude them too.

Claude Code's logs mostly don't say which account or API key a session ran on. `pt setup` can add a small hook to Claude Code that notes it from then on. It shows what it adds and asks first, and everything else works without it. Of a key it keeps [a short hash](#what-it-keeps-and-why). `pt setup --uninstall` removes the hook, and `pt privacy set auth_fingerprints off` deletes what it noted.

## Several computers

Run `pt login` on each computer and confirm it with the same sign-in. From the second one on, you also approve it on a computer you already use: `pt devices approve CODE`. Each sends its own totals and the leaderboard adds them together.

- API value, prompts, tool calls and tokens add up.
- Streaks, active days and records use your best computer, because adding them up would need daily data the site doesn't have.
- If two computers read the same copied or synced logs, that usage counts twice. Publish from one of them.

## What a signature proves

Every computer signs what it sends, so nobody else can publish as you. It doesn't prove the numbers are true, since the logs are files on your own machine. Leaderboards say "self-reported" for that reason.
