"""Write docs/guide/ from the definitions the app uses: python scripts/build_docs.py

Never edit docs/guide/*.md by hand. tests/test_guide.py fails if they don't match the code.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from promptempo import icons  # noqa: E402
from promptempo.analysis import game, insights, personas  # noqa: E402
from promptempo.collect import all_adapters  # noqa: E402
from promptempo.text import compact, money  # noqa: E402

NOTE = "<!-- Written by scripts/build_docs.py. Change the code or that script, not this file. -->\n\n"
BLUE = "#3987e5"

# How each badge is counted, in words. Thresholds come from insights.FAMILIES.
COUNTED = {
    "tokens": ("Every token a model read or wrote for you: input, output, cache reads and cache writes.",
               "Cache reads are most of it. An agent rereads the whole conversation on every step, so long sessions add up fast."),
    "output": ("Only the tokens models wrote: code, replies and thinking.", "A million tokens is roughly eight novels."),
    "cost": ("What all your usage would cost at API list prices.", "Same number as your level. It isn't what you paid if you're on a subscription."),
    "streak": ("Your longest run of days in a row with at least one prompt or response.", "Days are local time. Today doesn't break a streak until it's over."),
    "days": ("Days with at least one prompt or response.", "They don't have to be in a row."),
    "prompts": ("Messages you typed.", "Tool results, slash commands and messages between agents don't count."),
    "bigday": ("The most prompts you typed in a single day.", "One heavy day is enough."),
    "deep": ("The most prompts you typed in a single session.", "Resuming a session keeps counting."),
    "calls": ("Every time an agent used a tool: read a file, ran a command, searched, edited.", "Agents do this on their own, so it grows with how much you delegate."),
    "shell": ("Tool calls that ran a shell command.", "Counts Bash in Claude Code and the matching tool in other apps."),
    "agents": ("Times an agent started another agent.", "Claude Code's Agent and Task tools, and the matching tool in other apps."),
    "solo": ("The longest stretch an agent kept working with no prompt from you.",
             f"A gap of more than {insights.IDLE // 60} minutes between responses ends the run, so leaving a window open does nothing."),
    "parallel": ("The most sessions that produced a response in the same five minutes.", "Subagents belong to the session that started them."),
    "tools": ("Different AI coding tools with recorded activity.", "See the supported tools in [How it's counted](how-its-counted.md)."),
    "models": ("Different models you've used.", "Dated versions of one model count once."),
    "projects": ("Different project folders you've worked in.", "Only the number is ever shared, never the names."),
    "night": ("Prompts typed between midnight and 5 am.", "Local time."),
    "dawn": ("Prompts typed between 5 and 8 am.", "Getting up early and not going to bed both work."),
    "weekend": ("Prompts typed on a Saturday or Sunday.", "Local time."),
}

# What each type tends to look like: strength, watch out for, opposite number.
NOTES = {
    "NTAM": ("Gets a full workday out of the hours you're asleep", "Waking up to a very thorough answer to the wrong question"),
    "NTAS": ("Nothing sits in your head overnight", "Branches you don't remember starting"),
    "NTHM": ("You catch the problem while it's still small", "The fix that only made sense at 3 am"),
    "NTHS": ("Fast, calm, gone", "Doing it every night and calling it on-call"),
    "NVAM": ("The plan is good enough to leave alone", "Ten pages of plan, one wrong assumption on page one"),
    "NVAS": ("One message carries the whole job", "Nobody around to answer the question it comes back with"),
    "NVHM": ("Nothing gets lost, it's all written down", "The conversation outliving its usefulness"),
    "NVHS": ("You think before you send", "Saving up everything for a single message"),
    "DTAM": ("Keeps a lot moving without much typing", "Losing track of which one is landing"),
    "DTAS": ("No hovering", "Forgetting to look at what came back"),
    "DTHM": ("Steady and hard to fool", "Doing by hand what an agent could do on its own"),
    "DTHS": ("Almost no waste", "Using a very large model to change one line"),
    "DVAM": ("Agents always know what done looks like", "Managing the plan instead of the result"),
    "DVAS": ("The brief is clear, so the work is too", "Coming back from lunch to a surprise"),
    "DVHM": ("You understand everything that ships", "Explaining it one more time instead of trusting it"),
    "DVHS": ("Feedback an agent can actually use", "Rewriting work that was already fine"),
}


def amount(unit, v):
    return money(v) if unit == "$" else f"{v:g} h" if unit == "h" else compact(v)


def table(head, rows, align=None):
    align = align or ["---"] * len(head)
    return "\n".join(["| " + " | ".join(head) + " |", "| " + " | ".join(align) + " |"] + ["| " + " | ".join(map(str, r)) + " |" for r in rows]) + "\n"


def img(name, alt="", size=28):
    return f'<img src="img/{name}.svg" width="{size}" height="{size}" alt="{alt}">'


def medal(icon, tier):
    """A hexagonal badge: its edge and icon take the tier's metal, an unearned one stays grey."""
    ink = icons.TIER_INK[tier - 1] if tier else "#6b717d"
    corners = " ".join(f"{28 + 25 * math.sin(i * math.pi / 3):.1f},{28 - 25 * math.cos(i * math.pi / 3):.1f}" for i in range(6))
    dots = "".join(f'<circle cx="{28 + (i - (tier - 1) / 2) * 6:.1f}" cy="45" r="1.7" fill="{ink}"/>' for i in range(tier))
    edge = 'fill-opacity=".16"' if tier else 'fill-opacity=".06" stroke-dasharray="3 4"'
    return (f'<svg width="56" height="56" viewBox="0 0 56 56" aria-hidden="true"><polygon points="{corners}" fill="{ink}" {edge} '
            f'stroke="{ink}" stroke-width="2" stroke-linejoin="round"/>{icons.svg(icon, 22, 1.6, ink, (17, 15))}{dots}</svg>')


def opposite(code):
    return "".join(a["lo"] if c == a["hi"] else a["hi"] for c, a in zip(code, personas.AXES))


def index() -> str:
    return NOTE + f"""# The Promptempo guide

Promptempo reads the logs your AI coding tools already keep and turns them into numbers worth arguing about. This guide explains every one of them.

| | Guide | What's in it |
| --- | --- | --- |
| {img('i-ghost')} | [Vibe types](vibe-types.md) | The {len(personas.TYPES)} four-letter types, what each letter measures and where the line is |
| {img('i-gauge')} | [Levels and ranks](levels.md) | How API value becomes a level, and the {len(game.RANKS)} ranks from {game.RANKS[0][1]} to {game.RANKS[-1][1]} |
| {img('i-medal')} | [Badges](badges.md) | All {len(insights.FAMILIES)} badges, their {sum(len(f[4]) for f in insights.FAMILIES)} tiers and exactly what counts |
| {img('i-target')} | [Weekly quests](quests.md) | Three small goals a week that never reward spending more |
| {img('i-palette')} | [README badges and cards](readme-badges.md) | Badges for a README and images to post |
| {img('i-circle-dollar-sign')} | [How it's counted](how-its-counted.md) | API value, streaks, prompts and records, plus supported tools |
| {img('i-shield-check')} | [Privacy](privacy.md) | What a leaderboard profile contains, what it can't, and how accounts work |

## The short version

- **API value** is the headline: what your usage would cost at pay-as-you-go list prices. On a subscription it isn't your bill.
- **Level** comes from lifetime API value. Doubling it is worth three levels.
- **Vibe type** comes from how you work, not how much. Two people at level 10 and level 40 can share one.
- **Badges** are lifetime totals and personal bests. They're never taken away.
- **Everything is measured.** There's no quiz and nothing to fill in.

See yours with `pt me`, or open the dashboard with `pt ui`.
"""


def types_md() -> str:
    letters = table(["", "Letter", "Means", "You get it when", "Otherwise"], [
        (img(f"i-{icons.AXES[a['hi']]}") + " " + img(f"i-{icons.AXES[a['lo']]}"), f"**{a['hi']}** or **{a['lo']}**", f"{a['hi_name']} or {a['lo_name']}",
         f"{format(a['cut'], '.0%') if a['max'] <= 1 else a['cut']} or more {a['what']}", f"{a['lo_name']} ({a['lo']})") for a in personas.AXES])
    all_types = table(["", "Type", "Code", "In a line"], [(img(f"type-{c}"), f"[{n}](#{n.lower().replace(' ', '-')})", f"`{c}`", line) for c, (n, line) in personas.TYPES.items()])
    parts = []
    for c, (n, line) in personas.TYPES.items():
        traits = ", ".join((a["hi_name"] if ch == a["hi"] else a["lo_name"]).lower() for ch, a in zip(c, personas.AXES))
        good, bad = NOTES[c]
        opp = opposite(c)
        near = [x for i, a in enumerate(personas.AXES) for x in [c[:i] + (a["lo"] if c[i] == a["hi"] else a["hi"]) + c[i + 1:]]]
        link = lambda x: f"[{personas.TYPES[x][0]}](#{personas.TYPES[x][0].lower().replace(' ', '-')})"
        parts.append(f"### {n}\n\n{img('type-' + c, n, 48)}\n\n**`{c}`**: {traits}\n\n> {line}\n\n- **Good at:** {good}\n- **Watch out for:** {bad}\n"
                     f"- **Opposite:** {link(opp)}\n- **One letter away:** {', '.join(map(link, near))}\n")
    return NOTE + f"""# Vibe types

A vibe type is four letters, each measured from your logs. It needs at least {insights.MIN_PROMPTS} prompts; below that it would be noise.

## The four letters

{letters}
The cut-offs are the same for everybody and were picked by hand, not fitted to a group of people, so a type doesn't change because somebody else joined.

The dots on your card show how far you are from each line. Right next to it, one unusual week can flip a letter. If a tool doesn't record something, such as prompt lengths, that letter falls back to the second option and is marked "not recorded".

**A note on the third letter.** Tool calls per prompt says how much an agent does each time you speak. A long unattended run and a lot of small automatic steps both push it up.

## All {len(personas.TYPES)} types

{all_types}
{chr(10).join(parts)}
## Seeing yours

```
pt me                  # all time
pt me --range 30d      # just lately: types can drift
pt flex                # make the card
```
"""


def levels_md() -> str:
    ranks = [(img(f"rank-{at}"), f"**{name}**", f"{at}" + (f" to {game.RANKS[i + 1][0] - 1}" if i + 1 < len(game.RANKS) else " and up"), money(game.cost_at(at)) if at > 1 else "$0")
             for i, (at, name) in enumerate(game.RANKS)]
    ladder = [(n, money(game.cost_at(n)) if n > 1 else "$0", money(game.cost_at(n + 1) - game.cost_at(n)), game.rank_of(n)) for n in range(1, 51)]
    return NOTE + f"""# Levels and ranks

Your level comes from one number: the lifetime **API value** of your usage, meaning what it would cost at API list prices. Tokens don't count directly, because a token from a small model and one from a large model aren't worth the same.

**Doubling your API value is worth three levels.** Early levels go by in an afternoon, later ones take months, and there's no cap.

## Ranks

Each rank is named after something that uses about that much power, more or less.

{table(["", "Rank", "Levels", "Starts at (API value)"], ranks, ["---", "---", "---", "---:"])}
## The ladder

{table(["Level", "Reached at", "To the next level", "Rank"], ladder, ["---:", "---:", "---:", "---"])}
## Details

- Level *n* needs `{game.BASE:g} * (2 ^ ((n - 1) / 3) - 1)` dollars of API value.
- Usage only counts once it has a price. `pt prices` lists models without one and lets you set it.
- If a provider changes its list price, past usage is priced again and your level can move a little.
- Tools that don't record tokens, such as Cursor, add prompts and badges but no API value.
- Levels say how much AI you've run, not how good you are. That's why [quests](quests.md) reward other things.
- If you hide cost on your public profile, your level is hidden too, because it would give the cost away.
"""


def badges_md() -> str:
    tiers = insights.TIERS
    over = table(["", "Badge", "Counts", *tiers], [(img(f"badge-{f}", "", 36), f"[{n}](#{n.lower().replace(' ', '-').replace(',', '')})", what, *(amount(u, s) for s in steps))
                                                     for f, n, what, u, steps in insights.FAMILIES], ["---", "---", "---", "---:", "---:", "---:", "---:"])
    parts = []
    for f, n, what, u, steps in insights.FAMILIES:
        body, tip = COUNTED[f]
        parts.append(f"### {n}\n\n{img('badge-' + f, n, 56)}\n\n{body} {tip}\n\n" + table(tiers, [[f"{amount(u, s)}" for s in steps]], ["---:"] * 4))
    return NOTE + f"""# Badges

There are {len(insights.FAMILIES)} badges with {len(tiers)} tiers each, {sum(len(x[4]) for x in insights.FAMILIES)} in total. A medal's metal shows its tier and the dots count it: one for {tiers[0].lower()}, four for {tiers[3].lower()}.

{' '.join(img(f'tier-{i}', t, 56) for i, t in enumerate(['Not yet', *tiers]))}

Not yet, {', '.join(t.lower() for t in tiers)}.

- Badges look at your whole history, not the period you've selected.
- Once earned they stay, because the counts behind them only go up.
- `pt me` lists them all with what's next. The dashboard shows the closest ones first.
- On a leaderboard with at least 20 people, a profile also shows how rare each badge is.

## All badges

{over}
{chr(10).join(parts)}"""


def quests_md() -> str:
    unit = {"pct": lambda g: f"{g:.0%}", "h": lambda g: f"{g:g} h", "n": lambda g: f"{g:g}"}
    return NOTE + f"""# Weekly quests

Every Monday brings three quests from a list of {len(game.QUESTS)}. They're picked by date, so everybody gets the same three, and the full list comes around every {len(game.QUESTS) // 3} weeks.

Levels already reward using more. Quests reward range, efficiency and the occasional day off. None of them asks you to spend more.

{table(["", "Quest", "What to do", "Goal"], [(img(f"i-{icon}"), f"**{n}**", what, unit[u](g)) for _, n, what, icon, g, u in game.QUESTS], ["---", "---", "---", "---:"])}
## Details

- A week runs Monday to Sunday in local time.
- **Bargain hunter** compares API value per prompt with last week, so it needs a last week.
- **Touch grass** counts full days that have already passed. Today doesn't count until it's over.
- Quests stay on your computer. They aren't part of a public profile and earn no levels or badges.
"""


def readme_badges_md() -> str:
    return NOTE + """# README badges and cards

## Badges

They come from the site, so there are none without a public profile. Publish first, then open your profile on the site while you're signed in, or press README badges on the Share page of the dashboard. Each badge has a line to copy.

They change each time you publish, and stop working when you take your profile down. A badge only appears if there's something behind it: `cost`, `month` and `level` are missing when you've hidden cost, and `solo` needs a run of at least half an hour.

## Cards to post

```
pt flex                          # portrait, for feeds
pt flex --template typestory     # tall, for stories
pt flex --template link          # wide, for link previews
pt flex --range 30d --theme light
pt flex --to bluesky             # opens the post with the text filled in
```

Cards are made on your computer. Attach the image yourself, because a link can't carry one.
"""


def counted_md() -> str:
    rows = [(a.name, a.vendor, "Yes" if a.token_data else "No tokens recorded", "Sample files only" if a.experimental else "Real logs") for a in all_adapters()]
    return NOTE + f"""# How it's counted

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

{table(["Term", "Means"], [
        ("Prompt", "A message you typed. Commands, tool results and messages between agents are left out"),
        ("Response", "One reply from a model. One prompt often leads to dozens"),
        ("Tool call", "An agent used a tool: read, edit, run, search"),
        ("Session", "One conversation, however often you come back to it"),
        ("Active day", "A local calendar day with at least one prompt or response"),
        ("Streak", "Active days in a row. Today doesn't break it until it's over"),
        ("Unattended run", f"Time an agent kept responding with no prompt from you. A gap over {insights.IDLE // 60} minutes ends it"),
        ("At once", "Sessions that each produced a response in the same five minutes"),
        ("Agent hours", f"Time between responses, added up over all sessions, leaving out gaps over {insights.IDLE // 60} minutes. It can pass 24 hours a day"),
        ("Cache hit rate", "Share of input tokens read from cache, which costs far less")])}
## The dial

The round chart on your card is a 24-hour clock with midnight at the top. Each ring is a weekday, Monday innermost. Stronger color means more prompts in that hour.

## Supported tools

{table(["Tool", "Made by", "API value", "Checked against"], rows)}
"Sample files only" means the reader was written from the tool's documented format and tested on made-up logs. If its numbers look off, please report it.

Tools delete old logs. Promptempo keeps the numbers it has already read, so collect now and then: `pt setup --schedule` does it for you.
"""


def privacy_md() -> str:
    return NOTE + """# Privacy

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
"""


def build() -> dict[str, str]:
    """{path under docs/guide: contents}."""
    out = {"README.md": index(), "vibe-types.md": types_md(), "levels.md": levels_md(), "badges.md": badges_md(), "quests.md": quests_md(),
           "readme-badges.md": readme_badges_md(), "how-its-counted.md": counted_md(), "privacy.md": privacy_md()}
    ns = 'xmlns="http://www.w3.org/2000/svg" '
    stand = lambda s: s.replace("<svg ", "<svg " + ns, 1) + "\n"
    used = {"ghost", "gauge", "medal", "target", "palette", "circle-dollar-sign", "shield-check", *icons.AXES.values(), *(q[3] for q in game.QUESTS)}
    out |= {f"img/i-{n}.svg": stand(icons.svg(n, 28, 1.6, BLUE)) for n in sorted(used)}
    out |= {f"img/type-{c}.svg": stand(icons.svg(n, 48, 2, BLUE)) for c, n in icons.TYPES.items()}
    out |= {f"img/rank-{at}.svg": stand(icons.svg(icons.RANKS[n][0], 28, 1.6, icons.RANKS[n][1])) for at, n in game.RANKS}
    out |= {f"img/badge-{f[0]}.svg": stand(medal(icons.FAMILIES[f[0]], 3)) for f in insights.FAMILIES}
    out |= {f"img/tier-{t}.svg": stand(medal("receipt", t)) for t in range(5)}
    return out


if __name__ == "__main__":
    base = ROOT / "docs" / "guide"
    files = build()
    (base / "img").mkdir(parents=True, exist_ok=True)
    for old in base.rglob("*.*"):
        if old.is_file() and str(old.relative_to(base)) not in files:
            old.unlink()
    for name, text in files.items():
        (base / name).write_text(text)
    print(f"wrote {len(files)} files to {base}")
