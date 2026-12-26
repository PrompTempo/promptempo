"""What Claude Code still knows about sessions whose logs are gone. It deletes logs after 30 days by default, so whoever
installs Promptempo later has lost the months before. Three files outlive the logs:

  history.jsonl     every prompt you typed, with its time, session and folder. Exact, but without tokens
  .claude.json      per folder, the tokens of the last session there. Exact
  stats-cache.json  tokens per day and model. Too high: a reply is logged on several lines, and it adds up all of them

The first two are counted like any log. The third only gives an estimate, so it's off until you ask for it:
`pt config set sources.estimate_deleted true`. It's scaled down by how much too high the file is on days that both have,
less what is already counted. Its sessions are called estimate-<day>, and accounts.scoped() keeps them out of everything
that's published or sent. Setting it to false removes them.
"""
from __future__ import annotations

import collections
import datetime as dt

from .. import paths
from ..db import meta_get, meta_set
from .util import clean_project, first_line, num, obj, read_small, sub

TOOL = "claude-code"
ESTIMATE = "estimate-"                  # how the id of an estimated session starts
FROM, DONE = "claude_logs_from", "claude_estimate"
KINDS = ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")
OVERLAP_DAYS = 14                       # fewer days in both say too little about how far the file is off
RATIO = (1.0, 4.0)                      # further off than this, it isn't the same usage


def logs_from(c) -> str | None:
    """The first day whose logs were all still there when they were first read. Remembered, because a log that grows
    looks younger."""
    day = meta_get(c.con, FROM)
    if not day:
        oldest = c.con.execute("SELECT min(mtime) FROM files WHERE tool=?", (TOOL,)).fetchone()[0]
        if oldest is None:
            return None
        day = dt.date.fromtimestamp(oldest).isoformat()
        meta_set(c.con, FROM, day)
    return day


def collect(c, typed, plain_model) -> None:
    """Call it after the logs were read, so what they hold comes first."""
    c.flush()
    day = logs_from(c)
    if day:
        until = dt.datetime.combine(dt.date.fromisoformat(day), dt.time()).timestamp()
        prompts(c, typed, until)
        last_sessions(c, plain_model, until)
        if c.cfg.get("sources.estimate_deleted") is True:
            estimate(c, plain_model, day)
    if c.cfg.get("sources.estimate_deleted") is not True and meta_get(c.con, DONE):
        for table in ("usage", "sessions"):
            c.con.execute(f"DELETE FROM {table} WHERE tool=? AND sid GLOB ?", (TOOL, ESTIMATE + "*"))
        c.con.execute("DELETE FROM meta WHERE k=?", (DONE,))
        c.con.commit()


def prompts(c, typed, until: float) -> None:
    """Prompts of sessions without a log. Of the text only the length is kept, and the title like for any other session."""
    found = collections.defaultdict(list)

    def line(b, _):
        d = obj(b) or {}
        text, ts = typed(d.get("display")), num(d.get("timestamp")) / 1000
        if d.get("sessionId") and ts and text and not text.lstrip().startswith(("/", "!")):         # commands
            found[str(d["sessionId"])].append((ts, text, d.get("project")))

    c.read_lines(paths.claude_dir() / "history.jsonl", TOOL, line)
    have = {sid for (sid,) in c.con.execute("SELECT DISTINCT sid FROM msgs WHERE tool=?", (TOOL,))}
    for sid, rows in found.items():
        if sid in have or max(ts for ts, *_ in rows) >= until:
            continue
        for ts, text, cwd in rows:
            c.sess(TOOL, sid, ts=ts, project=clean_project(cwd) if cwd else None, project_path=cwd, title=first_line(text), rank=1)
            c.msg(TOOL, f"history:{sid}:{ts}", sid, ts, "user", len(text))
    c.flush()


def last_sessions(c, plain_model, until: float) -> None:
    """Tokens of the last session in each folder, if nothing of it was counted. The file has no time, so it's the last prompt's."""
    home = paths.claude_dir()
    d = obj(read_small(home / ".claude.json")) or obj(read_small(paths.HOME / ".claude.json"))
    for folder in sub(d, "projects"):
        p = sub(d, "projects", folder)
        sid, used = p.get("lastSessionId"), sub(p, "lastModelUsage")
        if not sid or not used or c.con.execute("SELECT 1 FROM usage WHERE tool=? AND sid=?", (TOOL, str(sid))).fetchone():
            continue
        row = c.con.execute("SELECT max(ts) FROM msgs WHERE tool=? AND sid=?", (TOOL, str(sid))).fetchone()
        if row[0] and row[0] < until:
            for model in used:
                c.usage(TOOL, f"{sid}:last:{model}", sid, row[0], plain_model(model), *(sub(used, model).get(k) for k in KINDS), speed="sum")
    c.flush()


def estimate(c, plain_model, day: str) -> None:
    """Tokens per day and model for the days before `day`. Done once, so the past doesn't change with every collection."""
    if meta_get(c.con, DONE):
        return
    d = obj(read_small(paths.claude_dir() / "stats-cache.json")) or {}
    days = {}
    for x in d.get("dailyModelTokens") or []:
        by = collections.Counter()
        for m in sub(x, "tokensByModel"):
            by[plain_model(m)] += num(x["tokensByModel"][m])
        days[str(x.get("date"))] = by
    last = str(d.get("lastComputedDate") or max(days, default=""))
    have = collections.defaultdict(collections.Counter)
    for at, model, n in c.con.execute("SELECT date(ts,'unixepoch','localtime'), model, sum(inp+out+cread+cw5+cw1) FROM usage "
                                      "WHERE tool=? AND ts IS NOT NULL GROUP BY 1, 2", (TOOL,)):
        have[at][plain_model(model)] += n
    # the two don't always give a reply the same day, so only sums over many days are compared
    both = [x for x in days if day <= x < last and sum(have[x].values())]
    counted = sum(sum(have[x].values()) for x in have if day <= x < last)
    if len(both) < OVERLAP_DAYS or not counted:
        return
    ratio = sum(sum(days[x].values()) for x in days if day <= x < last) / counted
    if not RATIO[0] <= ratio <= RATIO[1]:
        return
    gone = sorted(x for x in days if x < day)
    mix = collections.defaultdict(lambda: [0] * len(KINDS))
    for m in sub(d, "modelUsage"):
        mix[plain_model(m)] = [a + num(sub(d, "modelUsage", m).get(k)) for a, k in zip(mix[plain_model(m)], KINDS)]
    for model in sorted({m for x in gone for m in days[x]}):
        total = sum(days[x][model] for x in gone)
        missing = total / ratio - sum(have[x][model] for x in list(have) if gone[0] <= x < day)
        if missing <= 0 or not sum(mix[model]):
            continue
        for x in gone:
            if n := missing * days[x][model] / total:
                ts = dt.datetime.combine(dt.date.fromisoformat(x), dt.time(12)).timestamp()
                c.sess(TOOL, ESTIMATE + x, ts=ts, title="Estimate: logs deleted by Claude Code", rank=3)
                c.usage(TOOL, f"{ESTIMATE}{x}:{model}", ESTIMATE + x, ts, model, *(n * k / sum(mix[model]) for k in mix[model]), speed="sum")
    c.flush()
    meta_set(c.con, DONE, f"{ratio:.3f}")
    c.con.commit()
