"""One made-up session in the format of each tool whose reader was written from its documentation, then the same files broken."""
import json
import os
import random
import sqlite3
import time

import pytest

from conftest import T0, jsonl, q
from promptempo import core, db, privacy
from promptempo.collect import engine, util

MS = 1794000000000
S = MS / 1000


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else (value if isinstance(value, str) else json.dumps(value)).encode())


def database(path, **tables):
    """tables: name=(columns, rows)"""
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    for name, (cols, rows) in tables.items():
        con.execute(f"CREATE TABLE {name}({cols})")
        con.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(cols.split(',')))})", rows)
    con.commit()
    con.close()


def zstd(data):
    try:
        from compression import zstd as z
        return z.compress(data)
    except ImportError:
        return pytest.importorskip("zstandard").ZstdCompressor().compress(data)


# ---- the same little conversation, the way each tool writes it --------------------------------

def amp(h):
    write(h / ".local/share/amp/threads/T-1.json", {"id": "T-1", "title": "Parser", "created": MS, "env": {"initial": {"trees": [{"displayName": "repo"}]}}, "messages": [
        {"role": "user", "messageId": 0, "content": [{"type": "text", "text": "write it"}]},
        {"role": "assistant", "messageId": 1, "content": [{"type": "tool_use", "id": "t1", "name": "Bash"}],
         "usage": {"model": "claude-opus-5-5", "inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 30, "cacheCreationInputTokens": 40}}]})


def droid(h):
    jsonl(h / ".factory/sessions/repo/d1.jsonl", [
        {"type": "session_start", "cwd": str(h / "repo"), "title": "Parser"},
        {"type": "message", "id": "a", "timestamp": T0, "message": {"role": "user", "content": [{"type": "text", "text": "write it"}]}},
        {"type": "message", "id": "b", "timestamp": T0, "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Bash"}]}}])
    write(h / ".factory/sessions/repo/d1.settings.json", {"model": "custom:claude-opus-5-5", "tokenUsage": {
        "inputTokens": 10, "outputTokens": 20, "cacheReadTokens": 30, "cacheCreationTokens": 40, "thinkingTokens": 5}})


def goose(h):
    database(h / ".local/share/goose/sessions/sessions.db",
             messages=("id, session_id, role, content_json, created_timestamp", [
                 (1, "g1", "user", json.dumps([{"type": "text", "text": "write it"}]), S),
                 (2, "g1", "assistant", json.dumps([{"type": "toolRequest", "id": "t1", "toolCall": {"value": {"name": "Bash"}}}]), S)]),
             usage_ledger=("id, session_id, created_timestamp, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, cost",
                           [(1, "g1", S, "claude-opus-5-5", 80, 20, 30, 40, 0.1)]),
             sessions=("id, name, working_dir, created_at, updated_at", [("g1", "Parser", str(h / "repo"), "2026-11-06 21:20:00", "2026-11-06 21:20:00")]))


def crush(h):
    write(h / ".local/share/crush/projects.json", {"projects": [{"path": str(h / "repo")}]})
    database(h / "repo/.crush/crush.db", sessions=("id, parent_session_id, title, cost, created_at, updated_at", [("c1", None, "Parser", 0.5, S, S)]),
             messages=("id, session_id, role, parts, created_at", [
                 ("m1", "c1", "user", json.dumps([{"type": "text", "data": {"text": "write it"}}]), S),
                 ("m2", "c1", "assistant", json.dumps([{"type": "tool_call", "data": {"id": "t1", "name": "Bash"}}]), S)]))


def kimi(h):
    base = h / ".kimi-code"
    jsonl(base / "session_index.jsonl", [{"sessionId": "k1", "workDir": str(h / "repo")}])
    write(base / "sessions/wd/k1/state.json", {"title": "Parser"})
    jsonl(base / "sessions/wd/k1/agents/main/wire.jsonl", [
        {"type": "turn.prompt", "time": MS, "input": [{"type": "text", "text": "write it"}]},
        {"type": "context.append_loop_event", "time": MS + 1, "event": {"type": "tool.call", "toolCallId": "t1", "name": "Bash"}},
        {"type": "usage.record", "time": MS + 2, "model": "kimi-code/claude-opus-5-5", "usageScope": "turn",
         "usage": {"inputOther": 10, "output": 20, "inputCacheRead": 30, "inputCacheCreation": 40}}])


def pi(h, at=".pi/agent/sessions/repo/p1.jsonl"):
    jsonl(h / at, [
        {"type": "session", "id": "p1", "timestamp": T0, "cwd": str(h / "repo")}, {"type": "session_info", "name": "Parser"},
        {"type": "message", "id": "a", "timestamp": T0, "message": {"role": "user", "content": "write it"}},
        {"type": "message", "id": "b", "timestamp": T0, "message": {"role": "assistant", "model": "anthropic/claude-opus-5-5", "content": [{"type": "toolCall", "id": "t1", "name": "Bash"}],
                                                                    "usage": {"input": 10, "output": 20, "cacheRead": 30, "cacheWrite": 40}}}])


def openclaw(h):
    pi(h, ".openclaw/agents/main/sessions/p1.jsonl")


def aider(h):
    write(h / ".aider.chat.history.md", "# aider chat started at 2026-11-10 12:00:00\n\n> Main model: anthropic/claude-opus-5-5 with diff\n\n#### write it\n\n"
          "Done\n\n> Tokens: 80 sent, 40 cache write, 30 cache hit, 20 received. Cost: $0.01 message, $0.01 session.\n")


def continue_dev(h):
    database(h / ".continue/dev_data/devdata.sqlite", tokens_generated=("id, model, provider, tokens_generated, tokens_prompt, timestamp",
                                                                        [(1, "claude-opus-5-5", "anthropic", 20, 10, "2026-11-10 12:00:00")]))
    write(h / ".continue/sessions/sessions.json", [{"sessionId": "n1", "dateCreated": str(MS)}])
    write(h / ".continue/sessions/n1.json", {"sessionId": "n1", "title": "Parser", "workspaceDirectory": (h / "repo").as_uri(), "history": [
        {"message": {"role": "user", "content": "write it"}}, {"message": {"role": "assistant", "content": "", "toolCalls": [{"id": "t1", "function": {"name": "Bash"}}]}}]})


def zed(h):
    thread = {"title": "Parser", "model": {"model": "claude-opus-5-5"}, "messages": [
        {"User": {"id": "u1", "content": [{"Text": "write it"}]}}, {"Agent": {"content": [{"ToolUse": {"id": "t1", "name": "Bash"}}]}}],
        "cumulative_token_usage": {"input_tokens": 10, "output_tokens": 20, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 40}}
    database(h / ".local/share/zed/threads/threads.db", threads=("id, summary, updated_at, data_type, data, folder_paths",
                                                                 [("z1", "Parser", T0, "zstd", zstd(json.dumps(thread).encode()), str(h / "repo"))]))


def qwen(h):
    base = {"sessionId": "q1", "timestamp": T0, "cwd": str(h / "repo")}
    jsonl(h / ".qwen/projects/repo/chats/q1.jsonl", [
        {**base, "uuid": "a", "type": "user", "message": {"parts": [{"text": "write it"}]}},
        {**base, "uuid": "b", "type": "assistant", "model": "claude-opus-5-5", "message": {"parts": [{"functionCall": {"id": "t1", "name": "Bash"}}]},
         "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 20, "cachedContentTokenCount": 30}},
        {**base, "type": "system", "subtype": "custom_title", "systemPayload": {"customTitle": "Parser"}}])


def copilot(h):
    jsonl(h / ".copilot/session-state/o1/events.jsonl", [
        {"type": "session.start", "id": "0", "timestamp": T0, "data": {"context": {"cwd": str(h / "repo")}, "selectedModel": "claude-opus-5-5"}},
        {"type": "user.message", "id": "1", "timestamp": T0, "data": {"content": "write it"}},
        {"type": "assistant.message", "id": "2", "timestamp": T0, "data": {"messageId": "m"}},
        {"type": "tool.execution_start", "id": "3", "timestamp": T0, "data": {"toolCallId": "t1", "toolName": "Bash"}},
        {"type": "session.usage_record", "id": "4", "timestamp": T0, "data": {"usage": {"inputTokens": 80, "outputTokens": 20, "cacheReadTokens": 30, "cacheWriteTokens": 40}}}])


def codex(h):
    sid = "0199aaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    lines = [{"timestamp": T0, "type": "session_meta", "payload": {"id": sid, "cwd": str(h / "repo")}}, {"timestamp": T0, "type": "turn_context", "payload": {"model": "claude-opus-5-5"}},
             {"timestamp": T0, "type": "event_msg", "payload": {"type": "user_message", "message": "write it"}},
             {"timestamp": T0, "type": "response_item", "payload": {"type": "function_call", "name": "Bash", "call_id": "t1"}},
             {"timestamp": T0, "type": "event_msg", "payload": {"type": "token_count", "info": {"last_token_usage": {"input_tokens": 40, "cached_input_tokens": 30, "output_tokens": 20},
                                                                                                "total_token_usage": {"total_tokens": 60}}}}]
    write(h / f".codex/sessions/2026/11/10/rollout-2026-11-10T12-00-00-{sid}.jsonl.zst", zstd("\n".join(map(json.dumps, lines)).encode()))


ALL = (10, 20, 30, 40)          # input, output, cache reads, cache writes
TOOLS = [(amp, "amp", ALL), (droid, "droid", ALL), (goose, "goose", ALL), (crush, "crush", (0, 0, 0, 0)), (kimi, "kimi", ALL), (pi, "pi", ALL), (openclaw, "openclaw", ALL),
         (aider, "aider", ALL), (continue_dev, "continue", (10, 20, 0, 0)), (zed, "zed", ALL), (qwen, "qwen-code", (10, 20, 30, 0)), (copilot, "copilot-cli", ALL),
         (codex, "codex", (10, 20, 30, 0))]


@pytest.mark.parametrize("make, tool, tokens", TOOLS, ids=[t[1] for t in TOOLS])
def test_a_session_of_each_tool(home, cfg, make, tool, tokens):
    make(home)
    assert core.collect(cfg)["error"] is None
    assert q("SELECT tool, sum(inp), sum(out), sum(cread), sum(cw5+cw1) FROM usage GROUP BY 1") == [(tool, *tokens)]
    assert q("SELECT total(cost) FROM usage")[0][0] > 0
    assert q("SELECT count(*) FROM msgs WHERE role='user' AND chars=8") == [(1,)]
    if tool != "aider":                 # its history doesn't name the tools it ran
        assert q("SELECT name FROM toolcalls") == [("Bash",)]
        assert q("SELECT title FROM sessions WHERE project='repo'") == [("write it" if tool in ("codex", "copilot-cli") else "Parser",)]
    before = q("SELECT count(*), sum(cost) FROM usage")
    assert core.collect(cfg)["new_usage"] == 0
    con = db.connect()
    privacy.mark_rescan(con)
    con.close()
    core.collect(cfg)                   # everything read a second time still counts once
    assert q("SELECT count(*), sum(cost) FROM usage") == before


def test_opencode_databases(home, cfg):
    """Both layouts of its database, in one file as after an upgrade, with a fork that repeats the original's messages."""
    js, j = json.dumps, lambda **k: json.dumps(k)
    tokens = {"input": 10, "output": 20, "reasoning": 5, "cache": {"read": 30, "write": 40}}
    session = "id, directory, title, time_created, time_updated"
    reply = j(model={"id": "gpt-5", "providerID": "openai"}, tokens=tokens, content=[{"type": "tool", "id": "t2", "name": "edit"}, None])
    database(home / ".local/share/opencode/opencode.db",
             session=(session, [("a", str(home / "repo"), "Old one", MS, MS)]),
             session_v2=(session + ", fork_session_id", [("b", str(home / "repo"), "New one", MS, MS, None), ("c", str(home / "repo"), "Fork", MS, MS, "b")]),
             message=("id, session_id, time_created, time_updated, data", [
                 ("m1", "a", MS, MS, j(role="user")), ("m2", "a", MS, MS, j(role="assistant", modelID="claude-opus-5-5", tokens=tokens, time={"created": MS})), ("m3", "a", MS, MS, "{broken")]),
             part=("id, message_id, session_id, time_created, time_updated, data", [
                 ("p1", "m1", "a", MS, MS, j(type="text", text="write it")), ("p2", "m1", "a", MS, MS, j(type="text", text="added by a tool", synthetic=True)),
                 ("p3", "m2", "a", MS, MS, j(type="tool", callID="t1", tool="bash"))]),
             session_message=("id, session_id, type, time_created, data", [
                 ("n1", "b", "user", MS, j(text="a new one")), ("n2", "b", "assistant", MS, reply), ("n3", "c", "user", MS, j(text="a new one")), ("n4", "c", "assistant", MS, reply), ("n5", "b", "user", MS, "[]")]),
             session_part=("message_id, session_id, call_id, type, data, ordinal", [("n2", "b", "t3", "tool", js({"name": "bash"}), 0), ("gone", "b", "t4", "tool", "x", 1)]))
    core.collect(cfg)
    assert q("SELECT sid, model, inp, out, cread, cw5 FROM usage ORDER BY sid") == [("a", "claude-opus-5-5", 10, 25, 30, 40), ("b", "gpt-5", 10, 25, 30, 40)]
    assert q("SELECT sid, chars FROM msgs WHERE role='user' AND chars>0 ORDER BY sid") == [("a", 8), ("b", 9)]
    assert q("SELECT sid, name FROM toolcalls ORDER BY sid, name") == [("a", "bash"), ("b", "bash"), ("b", "edit")]
    assert dict(q("SELECT sid, title FROM sessions"))["a"] == "Old one"
    before = q("SELECT count(*) FROM msgs"), q("SELECT count(*) FROM usage")
    core.collect(cfg)
    with db.connect() as con:
        con.execute("DELETE FROM files")
    core.collect(cfg)
    assert (q("SELECT count(*) FROM msgs"), q("SELECT count(*) FROM usage")) == before


@pytest.mark.parametrize("broken", ["not a database, but long enough to look at", ""])
def test_one_broken_database_does_not_hide_the_others(home, cfg, broken, monkeypatch):
    folder = home / ".local/share/opencode"
    reply = json.dumps({"role": "assistant", "modelID": "claude-opus-5-5", "tokens": {"input": 10, "output": 20}, "time": {"created": MS}})
    for name in ("opencode-a.db", "opencode-c.db"):
        database(folder / name, message=("id, session_id, time_created, time_updated, data", [(name, name, MS, MS, reply)]))
    write(folder / "opencode-b.db", broken)
    real = engine.open_readonly

    def opened(path, **k):
        if str(path).endswith("-b.db") and not broken:
            raise PermissionError("no")
        return real(path, **k)
    monkeypatch.setattr(engine, "open_readonly", opened)
    core.collect(cfg)
    assert q("SELECT sid, out FROM usage ORDER BY sid") == [("opencode-a.db", 20), ("opencode-c.db", 20)]


def test_windsurf_is_counted_but_not_read(home, cfg):
    write(home / ".codeium/windsurf/cascade/abcdefgh-1.pb", b"\x00encrypted")
    core.collect(cfg)
    assert q("SELECT tool, title FROM sessions") == [("windsurf", "Cascade conversation abcdefgh (encrypted)")]


# ---- broken and hostile files --------------------------------------------------------------------

NASTY = [None, True, -5, 1e400, float("nan"), 10 ** 30, "", "x" * 5000, "\x1b]0;hi\x07\ud83d", [], {}, [[]], {"a": None}, "2026-99-99T00:00:00Z", -1e18]


def spoil(value, rnd):
    """The same document with one thing in it replaced."""
    if rnd.random() < 0.15 or not isinstance(value, (dict, list)) or not value:
        return rnd.choice(NASTY)
    k = rnd.choice(list(value) if isinstance(value, dict) else range(len(value)))
    new = dict(value) if isinstance(value, dict) else list(value)
    new[k] = spoil(value[k], rnd)
    return new


def spoiled(text, rnd):
    out = []
    for ln in text.splitlines():
        try:
            out.append(json.dumps(spoil(json.loads(ln), rnd)) if rnd.random() < .6 else ln if rnd.random() < .7 else ln[:rnd.randrange(len(ln) + 1)])
        except ValueError:
            out.append(ln[::-1])
    return "\n".join(out) + "\n"


def response(sid, n=0):
    return {"type": "assistant", "uuid": f"u{sid}{n}", "sessionId": sid, "timestamp": T0, "requestId": f"r{sid}{n}",
            "message": {"id": f"m{sid}{n}", "model": "claude-opus-5-5", "usage": {"input_tokens": 1, "output_tokens": 1}}}


def test_broken_logs_never_stop_the_rest(home, cfg):
    """Every text log with random parts replaced, cut or scrambled, 25 times over. A healthy file is still read, and
    nothing odd reaches the database."""
    for make, _, _ in TOOLS:
        make(home)
    files = [p for p in home.rglob("*") if p.suffix in (".json", ".jsonl", ".md") and p.is_file()]
    good = {p: p.read_text() for p in files}
    rnd = random.Random(5)
    for i in range(25):
        for p in files:
            p.write_text(spoiled(good[p], rnd), encoding="utf-8")
            os.utime(p, (S + i, S + i))
        jsonl(home / f".claude/projects/p/ok{i}.jsonl", [response(f"ok{i}")])
        core.collect(cfg)
    assert q("SELECT count(*) FROM usage WHERE sid LIKE 'ok%'") == [(25,)]
    assert q("SELECT count(*) FROM usage WHERE inp<0 OR out<0 OR cread<0 OR cw5<0 OR cost<0 OR typeof(inp)!='integer' OR ts<946684800 OR ts>4102444800") == [(0,)]
    assert q("SELECT count(*) FROM sessions WHERE instr(title, char(27)) OR length(title)>200 OR length(sid)>200") == [(0,)]
    assert core.payload(cfg)["sessions"]


def test_files_that_are_not_what_they_seem(home, cfg):
    """Random bytes, an empty file, a folder, a pipe, a link in circles, a file that can't be opened, a database that isn't one."""
    base = home / ".claude/projects/p"
    write(base / "random.jsonl", random.Random(1).randbytes(100_000))
    write(base / "empty.jsonl", b"")
    write(base / "deep.jsonl", b'{"a":' * 50_000 + b"\n")
    write(base / "nul.jsonl", b"\0" * 5000 + b"\n")
    (base / "folder.jsonl").mkdir()
    if hasattr(os, "mkfifo"):
        os.mkfifo(base / "pipe.jsonl")
        (base / "circle.jsonl").symlink_to(base / "circle.jsonl")
        write(base / "locked.jsonl", b"{}\n")
        (base / "locked.jsonl").chmod(0)
    write(home / ".local/share/goose/sessions/sessions.db", b"this is no database" * 100)
    write(home / ".codex/sessions/2026/11/10/rollout-x.jsonl.zst", b"\x28\xb5\x2f\xfdnot zstd")
    write(home / ".codex/sessions/2026/11/10/rollout-y.jsonl.zst", zstd(b'{"type":"session_meta"}\n')[:-4])
    jsonl(base / "good.jsonl", [response("good")])
    started = time.monotonic()
    r = core.collect(cfg)
    assert time.monotonic() - started < 20
    assert q("SELECT sid FROM usage") == [("good",)]
    assert "goose" in r["error"] and "codex" in r["error"]


def test_a_small_file_that_unpacks_to_too_much(monkeypatch):
    monkeypatch.setattr(util, "UNPACKED", 5 << 20)
    assert util.unzstd(zstd(b"a" * (4 << 20))) == b"a" * (4 << 20)
    with pytest.raises(ValueError, match="too much"):
        util.unzstd(zstd(b"\0" * (50 << 20)))


def test_one_endless_line(home, cfg, monkeypatch):
    monkeypatch.setattr(engine, "MAX_LINE", 10_000)
    f = home / ".claude/projects/p/s.jsonl"
    jsonl(f, [response("s", 1)])
    with open(f, "a") as out:
        out.write('{"x": "' + "y" * 95_000 + '"}\n')
    jsonl(f, [response("s", 2)])
    r = core.collect(cfg)
    assert q("SELECT count(*) FROM usage") == [(2,)] and "1 line skipped, too long" in r["error"]


def test_errors_do_not_repeat_what_a_log_says():
    def boom():
        raise ValueError("my secret prompt")
    with pytest.raises(ValueError) as e:
        boom()
    assert engine._reason(e.value).startswith("ValueError at test_more_tools.py:")


def test_a_path_in_a_log_is_not_followed_out_of_the_home_folder(home, cfg, tmp_path):
    """A network share named in a tool's records could hang the collection."""
    other = tmp_path / "other"
    assert util.in_home(home / "x") and not util.in_home(other) and not util.in_home(f"{home}/x/../../other") and not util.in_home(None)
    database(other / ".crush/crush.db", sessions=("id, parent_session_id, title, cost, created_at, updated_at", [("c1", None, "x", 1.0, S, S)]),
             messages=("id, session_id, role, parts, created_at", []))
    write(home / ".local/share/crush/projects.json", {"projects": [{"path": str(other)}, {"path": str(home), "data_dir": str(other / ".crush")}]})
    core.collect(cfg)
    assert q("SELECT count(*) FROM sessions") == [(0,)]


def test_values_as_a_tool_wrote_them():
    assert [util.num(v) for v in (None, "12", -3, 10 ** 40, float("inf"), float("nan"), [], True)] == [0, 12, 0, 10 ** 15, 0, 0, 0, 1]
    assert [util.when(v) for v in (S, 0, -1, 1e15, float("nan"), "x", None)] == [S, None, None, None, None, None, None]
    assert [util.word(v) for v in ("a\nb", "", None, {}, "\x1b[2J", 5, "x" * 999)] == ["a b", None, None, None, None, "5", "x" * 200]
    assert util.any_ts(MS) == util.any_ts(str(S)) == S and util.any_ts("yesterday") is None
    assert list(util.pb(b"\xff" * 40)) == [] and list(util.pb(b"\x08\x05")) == [(1, 0, 5)]


# ---- what long real sessions do ----------------------------------------------------------

def claude_reply(sid, mid, out, model="claude-opus-5-5", **more):
    return {"type": "assistant", "uuid": f"{sid}-{mid}", "sessionId": sid, "timestamp": T0, "cwd": "/home/me/app",
            "message": {"id": mid, "model": model, "usage": {"input_tokens": 100, "output_tokens": out, "cache_read_input_tokens": 1000}}, **more}


def claude_total(sid, inp, out, read, model="claude-opus-5-5[1m]"):
    return {"type": "cost-state", "sessionId": sid, "startTime": 1794311990000, "modelUsage": {model: {"inputTokens": inp, "outputTokens": out, "cacheReadInputTokens": read}}}


def test_claude_compaction_is_counted_once_and_is_not_a_prompt(home, cfg):
    f = home / ".claude/projects/-home-me-app/s1.jsonl"
    summary = {"type": "user", "uuid": "u2", "sessionId": "s1", "timestamp": T0, "isCompactSummary": True, "message": {"content": "This session is being continued"}}
    jsonl(f, [{"type": "user", "uuid": "u1", "sessionId": "s1", "timestamp": T0, "message": {"content": "fix it"}}, claude_reply("s1", "m1", 50), claude_reply("s1", "m1", 50)])
    jsonl(home / ".claude/projects/-home-me-app/s1/subagents/agent-a.jsonl", [claude_reply("s1", "m2", 30, isSidechain=True)])
    core.collect(cfg)
    assert q("SELECT count(*), sum(out) FROM usage") == [(2, 80)]
    jsonl(f, [summary, claude_total("s1", 700, 280, 9000)])         # 500, 200 and 7000 more than the replies
    core.collect(cfg)
    assert q("SELECT sum(inp), sum(out), sum(cread), count(DISTINCT model) FROM usage") == [(700, 280, 9000, 1)]
    assert q("SELECT count(*) FROM msgs WHERE role='user'") == [(1,)]
    jsonl(f, [claude_reply("s1", "m3", 20), claude_total("s1", 900, 400, 12000)])       # the total goes on, with a second compaction
    core.collect(cfg)
    core.collect(cfg)
    assert q("SELECT sum(inp), sum(out), sum(cread) FROM usage") == [(900, 400, 12000)]


@pytest.mark.parametrize("fork, together", [("a-fork", True), ("z-fork", True), ("a-fork", False)])
def test_a_claude_fork_does_not_bring_its_parents_total(home, cfg, fork, together):
    base = home / ".claude/projects/-home-me-app"
    jsonl(base / "s1.jsonl", [claude_reply("s1", "m1", 50)])
    jsonl(base / "s1/subagents/agent-a.jsonl", [claude_reply("s1", "m2", 30, isSidechain=True)])
    jsonl(base / "s1.jsonl", [claude_total("s1", 200, 80, 2000)])
    if not together:
        core.collect(cfg)
    jsonl(base / f"{fork}.jsonl", [claude_reply(fork, "m1", 50), claude_reply(fork, "m9", 7), claude_total(fork, 300, 87, 3000)])
    core.collect(cfg)
    jsonl(base / f"{fork}.jsonl", [claude_reply(fork, "m10", 3), claude_total(fork, 400, 90, 4000)])
    core.collect(cfg)
    assert q("SELECT count(*), sum(out) FROM usage") == [(4, 90)]
    jsonl(base / "s1.jsonl", [claude_total("s1", 1200, 95, 9000)])      # the parent is summed up: 15 more than its replies
    core.collect(cfg)
    assert q("SELECT sum(out) FROM usage") == [(105,)]
    (base / "s1.jsonl").unlink()
    jsonl(base / f"{fork}.jsonl", [claude_total(fork, 9999, 999, 99999)])
    core.collect(cfg)
    assert q("SELECT sum(out) FROM usage") == [(105,)]                  # without its parent's log, a fork's total says nothing


def test_copilot_compaction(home, cfg):
    rec = {"accounting": {"sourceSessionId": "s1", "sequence": 1}, "model": "claude-sonnet-5-5", "inputTokens": 100, "outputTokens": 10, "cacheReadTokens": 80, "cacheWriteTokens": 5}
    jsonl(home / ".copilot/session-state/s1/events.jsonl", [
        {"type": "session.usage_record", "id": "e1", "timestamp": T0, "data": {"usage": rec}},
        {"type": "session.compaction_complete", "id": "e2", "timestamp": T0, "data": {"success": True, "compactionAttemptId": "c1", "compactionTokensUsed": {
            "model": "claude-sonnet-5-5", "inputTokens": 1000, "outputTokens": 60, "cacheReadTokens": 900, "cacheWriteTokens": 40}}},
        {"type": "session.compaction_complete", "id": "e3", "timestamp": T0, "data": {"success": False, "compactionAttemptId": "c2"}}])
    core.collect(cfg)
    assert q("SELECT inp, out, cread, cw5 FROM usage ORDER BY inp") == [(15, 10, 80, 5), (60, 60, 900, 40)]


def test_what_gemini_adds_is_not_a_prompt(home, cfg):
    row = lambda i, content: {"id": f"m{i}", "timestamp": T0, "type": "user", "content": content}
    jsonl(home / ".gemini/tmp/app/chats/session-2026-12-25.jsonl", [
        {"sessionId": "g1", "startTime": T0}, row(1, [{"text": "<session_context>\nThis is the Gemini CLI"}]), row(2, [{"text": "explain this"}]),
        row(3, [{"functionResponse": {"id": "t1", "name": "read_file", "response": {}}}]), row(4, [{"inlineData": {"mimeType": "image/png"}}])])
    core.collect(cfg)
    assert q("SELECT count(*) FROM msgs WHERE role='user'") == [(2,)]
    assert q("SELECT title FROM sessions") == [("explain this",)]


def test_what_goose_adds_is_not_a_prompt(home, cfg):
    f = home / ".local/share/goose/sessions/sessions.db"
    f.parent.mkdir(parents=True)
    con = sqlite3.connect(f)
    con.execute("CREATE TABLE sessions(id, name, working_dir, created_at, updated_at, session_type)")
    con.execute("CREATE TABLE messages(id, session_id, role, content_json, created_timestamp, metadata_json)")
    con.executemany("INSERT INTO sessions VALUES (?,?,?,?,?,?)", [("s1", "one", "/home/me/app", T0, T0, "user"), ("s2", "two", "/home/me/app", T0, T0, "sub_agent")])
    text = lambda t: json.dumps([{"type": "text", "text": t}])
    con.executemany("INSERT INTO messages VALUES (?,?,?,?,?,?)", [
        (1, "s1", "user", text("add tests"), 1794000000, '{"userVisible":true}'), (2, "s1", "user", text("<turn-context>now</turn-context>"), 1794000000, '{"userVisible":false}'),
        (3, "s1", "assistant", text("ok"), 1794000001, '{"userVisible":false}'), (4, "s2", "user", text("look into it"), 1794000002, '{"userVisible":true}')])
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT role, chars FROM msgs ORDER BY ts, role") == [("user", 9), ("assistant", None)]


def test_droid_splits_a_session_by_model(home, cfg):
    f = home / ".factory/sessions/-home-me-app/s1.settings.json"
    f.parent.mkdir(parents=True)
    (home / ".factory/settings.json").write_text(json.dumps({"customModels": [{"model": "claude-sonnet-5-5", "displayName": "My Sonnet"}, {"model": "a", "displayName": "Twin"}, {"model": "b", "displayName": "Twin"}]}))
    use = lambda i, o: {"inputTokens": i, "outputTokens": o, "cacheReadTokens": 0, "cacheCreationTokens": 0}
    write = lambda own, opus: f.write_text(json.dumps({"model": "claude-opus-5-5", "tokenUsage": {
        **use(own + opus, 2), "byModel": {"custom:My-Sonnet-0": use(own, 1), "claude-opus-5-5": use(opus, 1)}}}))
    write(100, 10)
    core.collect(cfg)
    write(150, 1000)
    core.collect(cfg)
    assert q("SELECT model, sum(inp), sum(out) FROM usage GROUP BY 1 ORDER BY 1") == [("claude-opus-5-5", 1000, 1), ("claude-sonnet-5-5", 150, 1)]


def test_droid_sessions_read_as_one_total_stay_whole(home, cfg):
    f = home / ".factory/sessions/-home-me-app/s1.settings.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"model": "custom:x-0", "tokenUsage": {"inputTokens": 100, "outputTokens": 5}}))
    core.collect(cfg)
    f.write_text(json.dumps({"model": "custom:x-0", "tokenUsage": {"inputTokens": 130, "outputTokens": 9, "byModel": {"custom:x-0": {"inputTokens": 130, "outputTokens": 9}}}}))
    core.collect(cfg)
    assert q("SELECT sum(inp), sum(out) FROM usage") == [(130, 9)]


def test_openclaw_database_without_packed_events(home, cfg):
    f = home / ".openclaw/agents/main/agent/openclaw-agent.sqlite"
    f.parent.mkdir(parents=True)
    con = sqlite3.connect(f)
    con.execute("CREATE TABLE transcript_events(session_id, seq, event_json, created_at)")
    con.execute("INSERT INTO transcript_events VALUES ('s1', 1, ?, 1794000000000)", (json.dumps({"type": "message", "id": "e1", "timestamp": T0, "message": {
        "role": "assistant", "model": "claude-opus-5-5", "usage": {"input": 10, "output": 20, "cacheRead": 30, "cacheWrite": 40}}}),))
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT inp, out, cread, cw5 FROM usage") == [(10, 20, 30, 40)]


def test_qwen_calls_only_in_its_ledger(home, cfg):
    row = lambda i, out: {"id": f"r{i}", "timestamp": T0, "sessionId": "s1", "model": "qwen3.7-plus", "source": "main", "inputTokens": 100, "cachedTokens": 60, "outputTokens": out}
    chat = lambda i, out: {"uuid": f"a{i}", "sessionId": "s1", "timestamp": T0, "type": "assistant", "model": "qwen3.7-plus", "cwd": "/home/me/app",
                           "usageMetadata": {"promptTokenCount": 100, "cachedContentTokenCount": 60, "candidatesTokenCount": out}}
    jsonl(home / ".qwen/projects/app/chats/s1.jsonl", [chat(1, 9)])
    jsonl(home / ".qwen/usage/token-usage-2026-12.jsonl", [row(1, 9), row(2, 7), row(3, 5)])
    core.collect(cfg)
    assert q("SELECT inp, out, cread FROM usage ORDER BY out") == [(40, 5, 60), (40, 7, 60), (40, 9, 60)]
    jsonl(home / ".qwen/projects/app/chats/s1.jsonl", [chat(3, 5)])         # the chat was written after the ledger was read
    core.collect(cfg)
    assert q("SELECT count(*) FROM usage") == [(3,)]


def test_a_pi_fork_keeps_the_original_whole(home, cfg):
    said = [{"type": "message", "id": f"e{i}", "timestamp": T0, "message": {"role": "user", "content": f"prompt {i}"}} for i in range(3)]
    for name, sid in (("2026-12-25T10-00-00_old", "old"), ("2026-12-25T11-00-00_a", "a")):
        jsonl(home / f".pi/agent/sessions/app/{name}.jsonl", [{"type": "session", "id": sid, "timestamp": T0, "cwd": "/home/me/app"}, *said])
    core.collect(cfg)
    assert q("SELECT sid, count(*) FROM msgs GROUP BY 1") == [("old", 3)]


def test_a_crush_subagent_is_not_you(home, cfg):
    f = home / ".local/share/crush/crush.db"
    f.parent.mkdir(parents=True)
    con = sqlite3.connect(f)
    con.execute("CREATE TABLE sessions(id, parent_session_id, title, cost, created_at, updated_at)")
    con.execute("CREATE TABLE messages(id, session_id, role, parts, created_at)")
    con.executemany("INSERT INTO sessions VALUES (?,?,?,?,1794000000,1794000000)", [("s1", None, "one", 0.5), ("s1$$t", "s1", "agent", 0.2)])
    con.executemany("INSERT INTO messages VALUES (?,?,'user','[]',1794000000)", [("m1", "s1"), ("m2", "s1$$t")])
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT sid FROM msgs") == [("s1",)]


def test_an_opencode_fork_is_not_billed_again(home, cfg):
    f = home / ".local/share/opencode/opencode.db"
    f.parent.mkdir(parents=True)
    con = sqlite3.connect(f)
    con.execute("CREATE TABLE session(id, directory, title, time_created, time_updated)")
    con.execute("CREATE TABLE message(id, session_id, time_created, time_updated, data)")
    con.execute("CREATE TABLE part(id, message_id, session_id, time_created, time_updated, data)")
    at, later = 1794000000000, 1794000900000
    con.executemany("INSERT INTO session VALUES (?,'/home/me/app',?,?,?)", [("s1", "one", at, later), ("s2", "one (fork #1)", later, later)])
    for mid, sid, when in (("1", "s1", at + 10), ("2", "s2", at + 10), ("3", "s2", later + 10)):        # 2 is the copy of 1
        con.execute("INSERT INTO message VALUES (?,?,?,?,?)", ("u" + mid, sid, when, later, json.dumps({"role": "user", "time": {"created": when}})))
        con.execute("INSERT INTO part VALUES (?,?,?,?,?,?)", ("p" + mid, "u" + mid, sid, when, later, json.dumps({"type": "text", "text": "add tests"})))
        con.execute("INSERT INTO message VALUES (?,?,?,?,?)", ("a" + mid, sid, when, later, json.dumps(
            {"role": "assistant", "modelID": "claude-opus-5-5", "time": {"created": when}, "tokens": {"input": 10, "output": 5, "cache": {}}})))
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT sid, count(*) FROM usage GROUP BY 1 ORDER BY 1") == [("s1", 1), ("s2", 1)]
    assert q("SELECT sid, count(*) FROM msgs WHERE role='user' GROUP BY 1 ORDER BY 1") == [("s1", 1), ("s2", 1)]


def test_what_opencode_adds_is_not_a_prompt(home, cfg):
    f = home / ".local/share/opencode/opencode.db"
    f.parent.mkdir(parents=True)
    con = sqlite3.connect(f)
    con.execute("CREATE TABLE session(id, parent_id, directory, title, time_created, time_updated)")
    con.execute("CREATE TABLE message(id, session_id, time_created, time_updated, data)")
    con.execute("CREATE TABLE part(id, message_id, session_id, time_created, time_updated, data)")
    at = 1794000000000
    con.executemany("INSERT INTO session VALUES (?,?,'/home/me/app','x',?,?)", [("s1", None, at, at), ("s2", "s1", at, at)])
    for mid, sid, part in (("m1", "s1", {"type": "text", "text": "add tests"}), ("m2", "s1", {"type": "compaction", "auto": True}),
                           ("m3", "s1", {"type": "text", "text": "Continue", "synthetic": True}), ("m4", "s1", {"type": "file"}), ("m5", "s2", {"type": "text", "text": "look"})):
        con.execute("INSERT INTO message VALUES (?,?,?,?,?)", (mid, sid, at, at, json.dumps({"role": "user", "time": {"created": at}})))
        con.execute("INSERT INTO part VALUES (?,?,?,?,?,?)", ("p" + mid, mid, sid, at, at, json.dumps(part)))
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT count(*), sum(chars) FROM msgs") == [(2, 9)]


def test_a_kimi_fork_is_not_billed_again(home, cfg):
    use = lambda at: {"type": "usage.record", "time": at, "model": "kimi-code/kimi-k3", "usage": {"inputOther": 10, "output": 5}, "usageScope": "turn"}
    base = home / ".kimi-code/sessions/wd_app"
    jsonl(base / "one/agents/main/wire.jsonl", [use(1794000000000)])
    jsonl(base / "two/agents/main/wire.jsonl", [use(1794000000000), {"type": "forked", "time": 1794000900000}, use(1794000910000)])
    (base / "one/state.json").write_text(json.dumps({"title": "one", "createdAt": 1794000000000}))
    (base / "two/state.json").write_text(json.dumps({"title": "Fork: one", "forkedFrom": "one", "createdAt": 1794000900001}))
    core.collect(cfg)
    assert q("SELECT sid, count(*) FROM usage GROUP BY 1 ORDER BY 1") == [("one", 1), ("two", 1)]


def test_a_codex_subagents_task_is_not_your_prompt(home, cfg):
    sid = "0199aaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    f = home / f".codex/sessions/2026/12/25/rollout-2026-12-25T12-00-00-{sid}.jsonl"
    asked = {"timestamp": T0, "type": "event_msg", "payload": {"type": "user_message", "message": "look into it"}}
    jsonl(f, [{"timestamp": T0, "type": "session_meta", "payload": {"id": sid, "cwd": "/home/me/app", "thread_source": "subagent", "parent_thread_id": "p", "base": "x" * 1100}}, asked])
    core.collect(cfg)
    jsonl(f, [asked])
    core.collect(cfg)
    assert q("SELECT count(*) FROM msgs WHERE role='user'") == [(0,)] and q("SELECT title FROM sessions") == [("look into it",)]
