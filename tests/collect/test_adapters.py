"""Each adapter against a small synthetic sample of its tool's format."""
import json
import sqlite3

import pytest

from conftest import T0, ag_gen, claude_rows, jsonl, make_antigravity_db, q
from promptempo import core, paths
from promptempo.collect import all_adapters


def test_claude_code_counts_and_cost(home, cfg):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    s = core.collect(cfg)
    assert s["new_usage"] == 1
    (inp, out, cr, cw1, cost, model), = q("SELECT inp, out, cread, cw1, cost, model FROM usage")
    assert (inp, out, cr, cw1, model) == (10, 200, 1_000_000, 1000, "claude-opus-5-5")
    # opus 5.5: $4 in, $20 out, $0.20 cache read, 1h cache write = 2x input
    assert cost == pytest.approx((10 * 4 + 200 * 20 + 1_000_000 * 0.2 + 1000 * 8) / 1e6)
    assert q("SELECT role, count(*) FROM msgs GROUP BY role ORDER BY role") == [("assistant", 2), ("user", 1)]
    assert q("SELECT chars FROM msgs WHERE role='user'") == [(len("fix the bug please"),)]
    assert q("SELECT name FROM toolcalls") == [("Bash",)]
    assert q("SELECT title, project, project_path, device FROM sessions") == [("Fixing the bug", "Proj", "/home/me/Proj", "test-box")]


def test_incremental_and_deleted_sources(home, cfg):
    f = home / ".claude/projects/-home-me-Proj/s1.jsonl"
    jsonl(f, claude_rows() * 30)       # > 1 KB so the append-resume path is used
    core.collect(cfg)
    s = core.collect(cfg)
    assert s["files_read"] == 0 and s["new_usage"] == 0
    jsonl(f, [{"sessionId": "s1", "type": "assistant", "uuid": "a9", "requestId": "r9", "timestamp": T0,
               "message": {"id": "m9", "model": "claude-sonnet-5-5", "usage": {"input_tokens": 5, "output_tokens": 5}}}])
    s = core.collect(cfg)
    assert s["files_read"] == 1 and s["new_usage"] == 1
    f.unlink()
    s = core.collect(cfg)
    assert s["files_missing"] == 1
    assert q("SELECT count(*) FROM usage")[0][0] == 2          # numbers survive the tool deleting its history


def test_antigravity(home, cfg):
    base = home / ".gemini/antigravity"
    make_antigravity_db(base / "conversations/c1.db",
                        steps=[(0, 14, 1794000000), (1, 15, 1794000010)],
                        gens=[(0, ag_gen(1000, 50, 20000, "gemini-3.8-flash-n", 1))])
    jsonl(base / "brain/c1/.system_generated/logs/transcript.jsonl",
          [{"step_index": 0, "type": "USER_INPUT", "created_at": "2026-11-10T12:00:00Z", "content": "<USER_REQUEST>\nbuild a thing\n</USER_REQUEST>"},
           {"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-11-10T12:00:10Z", "tool_calls": [{"name": "run_command"}]}])
    (base / "conversations/old.pb").write_bytes(b"\x07\xed" * 50)
    core.collect(cfg)
    (inp, out, cr, model, ts), = q("SELECT inp, out, cread, model, ts FROM usage")
    assert (inp, out, cr, model, ts) == (1000, 50, 20000, "gemini-3.8-flash-n", 1794000010)
    assert q("SELECT role, chars FROM msgs WHERE role='user'") == [("user", len("build a thing"))]
    assert q("SELECT name FROM toolcalls") == [("run_command",)]
    rows = dict(q("SELECT sid, title FROM sessions"))
    assert rows["c1"] == "build a thing" and rows["old"].startswith("Encrypted conversation")
    assert q("SELECT priced FROM usage")[0][0].startswith("gemini-3.8-flash (prefix)")


def test_extra_root_is_another_device(home, cfg):
    make_antigravity_db(home / "server-copy/antigravity-ide/conversations/c2.db", steps=[(0, 15, 1794000000)],
                        gens=[(0, ag_gen(1, 1, 0, "gemini-3.8-flash", 0))])
    cfg.set("sources.extra_roots", {"antigravity": [{"path": str(home / "server-copy"), "device": "server"}]})
    core.collect(cfg)
    assert q("SELECT device FROM usage") == [("server",)]


def test_codex_cli(home, cfg):
    sid = "0199aaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    jsonl(home / f".codex/sessions/2026/11/10/rollout-2026-11-10T12-00-00-{sid}.jsonl", [
        {"timestamp": T0, "type": "session_meta", "payload": {"id": sid, "cwd": "/home/me/repo", "timestamp": T0}},
        {"timestamp": T0, "type": "turn_context", "payload": {"model": "gpt-5-codex"}},
        {"timestamp": T0, "type": "event_msg", "payload": {"type": "user_message", "message": "add tests"}},
        {"timestamp": T0, "type": "response_item", "payload": {"type": "function_call", "name": "shell", "call_id": "c1"}},
        {"timestamp": T0, "type": "event_msg", "payload": {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": 1000, "cached_input_tokens": 600, "output_tokens": 300, "reasoning_output_tokens": 100},
            "total_token_usage": {"total_tokens": 1300}}}},
        {"timestamp": T0, "type": "event_msg", "payload": {"type": "agent_message", "message": "done"}},
    ])
    core.collect(cfg)
    assert q("SELECT model, inp, out, cread, reasoning FROM usage") == [("gpt-5-codex", 400, 300, 600, 100)]
    assert q("SELECT role, count(*) FROM msgs GROUP BY 1 ORDER BY 1") == [("assistant", 1), ("user", 1)]
    assert q("SELECT name FROM toolcalls") == [("shell",)]
    assert q("SELECT project FROM sessions") == [("repo",)]


def test_gemini_cli(home, cfg):
    p = home / ".gemini/tmp/abc123/chats/session-2026-11-10.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"sessionId": "g1", "projectHash": "abc123", "startTime": T0, "lastUpdated": T0, "messages": [
        {"id": "m1", "timestamp": T0, "type": "user", "content": "explain this"},
        {"id": "m2", "timestamp": T0, "type": "gemini", "content": "sure", "model": "gemini-3.1-pro",
         "tokens": {"input": 5000, "output": 100, "cached": 4000, "thoughts": 50, "tool": 0, "total": 5150},
         "toolCalls": [{"id": "t1", "name": "read_file"}]}]}))
    core.collect(cfg)
    assert q("SELECT model, inp, out, cread, reasoning FROM usage") == [("gemini-3.1-pro", 1000, 150, 4000, 50)]
    assert q("SELECT name FROM toolcalls") == [("read_file",)]


def test_opencode(home, cfg):
    st = home / ".local/share/opencode/storage"
    (st / "session/proj1").mkdir(parents=True)
    (st / "session/proj1/ses_1.json").write_text(json.dumps({"id": "ses_1", "title": "Refactor", "directory": "/home/me/app",
                                                              "time": {"created": 1794000000000, "updated": 1794000100000}}))
    (st / "message/ses_1").mkdir(parents=True)
    (st / "message/ses_1/msg_1.json").write_text(json.dumps({"id": "msg_1", "sessionID": "ses_1", "role": "user", "time": {"created": 1794000000000}}))
    (st / "message/ses_1/msg_2.json").write_text(json.dumps({"id": "msg_2", "sessionID": "ses_1", "role": "assistant",
                                                              "modelID": "some-unpriced-model", "time": {"created": 1794000005000},
                                                              "tokens": {"input": 100, "output": 20, "reasoning": 5, "cache": {"read": 50, "write": 10}},
                                                              "cost": 0.0123}))
    (st / "part/msg_2").mkdir(parents=True)
    (st / "part/msg_2/prt_1.json").write_text(json.dumps({"id": "prt_1", "messageID": "msg_2", "sessionID": "ses_1", "type": "tool",
                                                          "tool": "bash", "callID": "call_1"}))
    core.collect(cfg)
    assert q("SELECT inp, out, cread, cw5, cost, priced FROM usage") == [(100, 25, 50, 10, 0.0123, "reported by the tool")]
    assert q("SELECT title, project FROM sessions") == [("Refactor", "app")]
    assert q("SELECT name FROM toolcalls") == [("bash",)]


def test_cline_family(home, cfg):
    p = home / ".config/Code/User/globalStorage/saoudrizwan.claude-dev/tasks/1794000000000/ui_messages.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps([
        {"ts": 1794000000000, "type": "say", "say": "task", "text": "write a parser"},
        {"ts": 1794000001000, "type": "say", "say": "api_req_started",
         "text": json.dumps({"tokensIn": 300, "tokensOut": 40, "cacheReads": 1000, "cacheWrites": 200, "cost": 0.05})},
        {"ts": 1794000002000, "type": "ask", "ask": "tool", "text": json.dumps({"tool": "readFile", "path": "a.py"})},
        {"ts": 1794000003000, "type": "say", "say": "completion_result", "text": "done"},
    ]))
    core.collect(cfg)
    assert q("SELECT tool, inp, out, cread, cw5, cost FROM usage") == [("cline", 300, 40, 1000, 200, 0.05)]
    assert q("SELECT name FROM toolcalls") == [("readFile",)]
    assert q("SELECT title FROM sessions") == [("write a parser",)]


def test_vscode_copilot_mutation_log(home, cfg):
    ws = home / ".config/Code/User/workspaceStorage/abc"
    (ws / "chatSessions").mkdir(parents=True)
    (ws / "workspace.json").write_text(json.dumps({"folder": "file:///home/me/web"}))
    jsonl(ws / "chatSessions/s1.jsonl", [
        {"kind": 0, "v": {"sessionId": "s1", "creationDate": 1794000000000, "requests": []}},
        {"kind": 2, "k": ["requests"], "v": [{"requestId": "r1", "timestamp": 1794000001000, "modelId": "copilot/gpt-4.1",
                                              "message": {"text": "how do I center a div"}, "response": [{"value": "flexbox"}]}]},
    ])
    core.collect(cfg)
    assert q("SELECT role, chars FROM msgs ORDER BY role") == [("assistant", None), ("user", len("how do I center a div"))]
    assert q("SELECT title, project FROM sessions") == [("how do I center a div", "web")]


def test_cursor_composer(home, cfg):
    gs = home / ".config/Cursor/User/globalStorage"
    gs.mkdir(parents=True)
    con = sqlite3.connect(gs / "state.vscdb")
    con.execute("CREATE TABLE cursorDiskKV(key TEXT PRIMARY KEY, value BLOB)")
    con.execute("INSERT INTO cursorDiskKV VALUES (?, ?)", ("composerData:c1", json.dumps({
        "composerId": "c1", "name": "Login page", "createdAt": 1794000000000, "lastUpdatedAt": 1794000600000,
        "conversation": [{"bubbleId": "b1", "type": 1, "text": "make a login page"}, {"bubbleId": "b2", "type": 2, "text": "ok"}]})))
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT title FROM sessions") == [("Login page",)]
    assert q("SELECT role, count(*) FROM msgs GROUP BY 1 ORDER BY 1") == [("assistant", 1), ("user", 1)]


def test_detection_reports_every_adapter(home, cfg):
    jsonl(home / ".claude/projects/x/s.jsonl", claude_rows())
    dets = {d.tool: d for d in core.detect(cfg)}
    assert dets["claude-code"].found and not dets["codex"].found
    assert dets["codex"].experimental and not dets["cursor"].token_data


def test_cline_sessions(home, cfg):
    """Cline 4 and its CLI, with a subagent and a message Cline wrote itself."""
    d = home / ".cline/data/sessions/s1"
    d.mkdir(parents=True)
    (d / "s1.json").write_text(json.dumps({"session_id": "s1", "started_at": T0, "workspace_root": str(home / "repo"), "metadata": {"title": "Parser"}}))
    text = lambda t: [{"type": "text", "text": t}]
    reply = lambda i, **m: {"id": i, "role": "assistant", "ts": 1794000001000, "content": [{"type": "tool_use", "id": "call_1", "name": "run_commands"}],
                            "modelInfo": {"id": "claude-opus-5-5"}, "metrics": m}
    (d / "s1.messages.json").write_text(json.dumps({"sessionId": "s1", "messages": [
        {"id": "a", "role": "user", "ts": 1794000000000, "content": text('<user_input mode="act">write it</user_input>')},
        {"id": "b", "role": "user", "ts": 1794000000000, "content": text("[SYSTEM] carry on"), "metadata": {"userRunSpan": 0}},
        reply("c", inputTokens=80, outputTokens=20, cacheReadTokens=30, cacheWriteTokens=40),
        {"id": "e", "role": "user", "ts": 1794000002000, "content": [{"type": "tool_result", "tool_use_id": "call_1", "content": "hi"}]}]}))
    (d / "agent_1.messages.json").write_text(json.dumps({"sessionId": "s1__agent_1", "messages": [
        {"id": "f", "role": "user", "ts": 1794000001000, "content": text("look around")}, reply("g", inputTokens=5, outputTokens=6)]}))
    core.collect(cfg)
    assert q("SELECT tool, sid, model, inp, out, cread, cw5 FROM usage ORDER BY inp DESC") == [
        ("cline", "s1", "claude-opus-5-5", 10, 20, 30, 40), ("cline", "s1", "claude-opus-5-5", 5, 6, 0, 0)]
    assert q("SELECT chars FROM msgs WHERE role='user'") == [(8,)]
    assert q("SELECT name FROM toolcalls") == [("run_commands",)] * 2
    assert q("SELECT title, project FROM sessions") == [("Parser", "repo")]


def test_roo_code(home, cfg):
    """Its first message has no type of its own, and its tokensIn includes the cache."""
    p = home / ".config/Code/User/globalStorage/rooveterinaryinc.roo-cline/tasks/t1/ui_messages.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps([{"ts": 1794000000000, "type": "say", "say": "text", "text": "write a parser"},
                             {"ts": 1794000000500, "type": "say", "say": "api_req_started", "text": json.dumps(
                                 {"apiProtocol": "anthropic", "tokensIn": 80, "tokensOut": 20, "cacheReads": 30, "cacheWrites": 40, "cost": 0.05})},
                             {"ts": 1794000001000, "type": "say", "say": "text", "text": "Sure"}]))
    core.collect(cfg)
    assert q("SELECT role, chars FROM msgs ORDER BY ts") == [("user", 14), ("assistant", None)]
    assert q("SELECT title FROM sessions") == [("write a parser",)]
    assert q("SELECT inp, out, cread, cw5, cost FROM usage") == [(10, 20, 30, 40, 0.05)]


def test_kilo_code_database(home, cfg):
    """Kilo Code 7 keeps opencode's database under its own name."""
    p = home / ".local/share/kilo/kilo.db"
    p.parent.mkdir(parents=True)
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE session(id, directory, title, time_created, time_updated)")
    con.execute("CREATE TABLE message(id, session_id, time_created, time_updated, data)")
    ms = 1794000000000
    con.execute("INSERT INTO session VALUES ('k1', ?, 'Parser', ?, ?)", (str(home / "repo"), ms, ms))
    con.execute("INSERT INTO message VALUES ('m1', 'k1', ?, ?, ?)", (ms, ms, json.dumps({
        "role": "assistant", "modelID": "claude-opus-5-5", "providerID": "anthropic", "tokens": {"input": 10, "output": 20, "cache": {"read": 30, "write": 40}}})))
    con.commit()
    con.close()
    core.collect(cfg)
    assert q("SELECT tool, model, inp, out, cread, cw5 FROM usage") == [("kilo-code", "claude-opus-5-5", 10, 20, 30, 40)]
    assert q("SELECT tool, title, project FROM sessions") == [("kilo-code", "Parser", "repo")]


def test_continue_cli_usage(home, cfg):
    d = home / ".continue/sessions"
    d.mkdir(parents=True)
    (d / "sessions.json").write_text(json.dumps([{"sessionId": "n1", "dateCreated": "1794000000000"}]))
    (d / "n1.json").write_text(json.dumps({"sessionId": "n1", "title": "Parser", "history": [
        {"message": {"role": "user", "content": "write it"}},
        {"message": {"role": "assistant", "content": "ok", "usage": {"model": "claude-opus-5-5", "prompt_tokens": 10, "completion_tokens": 20,
                                                                      "prompt_tokens_details": {"cache_read_tokens": 30, "cache_write_tokens": 40}}}}]}))
    core.collect(cfg)
    assert q("SELECT tool, model, inp, out, cread, cw5 FROM usage") == [("continue", "claude-opus-5-5", 10, 20, 30, 40)]


def test_vscode_copilot_credits(home, cfg):
    d = home / ".config/Code/User/globalStorage/emptyWindowChatSessions"
    d.mkdir(parents=True)
    (d / "s1.json").write_text(json.dumps({"sessionId": "s1", "creationDate": 1794000000000, "requests": [
        {"requestId": "r1", "timestamp": 1794000000000, "message": {"text": "write it"}, "response": [{"value": "ok"}],
         "promptTokens": 9000, "completionTokens": 50, "copilotCredits": 12.5},
        {"requestId": "r2", "timestamp": 1794000001000, "message": {"text": "and test it"}, "response": [{"value": "ok"}]}]}))
    core.collect(cfg)
    assert q("SELECT tool, inp, out, cost FROM usage") == [("vscode-copilot", 0, 0, 0.125)]


@pytest.mark.parametrize("tool, folder", [("opencode", "opencode"), ("kilo-code", "kilo")])
def test_windows_folders_of_opencode_and_kilo(home, monkeypatch, tool, folder):
    """Both use ~/.local/share on Windows as well, not AppData."""
    monkeypatch.setattr(paths, "SYSTEM", "Windows")
    monkeypatch.setenv("LOCALAPPDATA", str(home / "AppData/Local"))
    adapter = next(a for a in all_adapters() if a.id == tool)
    assert adapter.default_roots()[0].path == home / ".local/share" / folder


def test_antigravity_cli(home, cfg):
    make_antigravity_db(home / ".gemini/antigravity-cli/conversations/c3.db", steps=[(0, 15, 1794000000)],
                        gens=[(0, ag_gen(10, 20, 30, "gemini-3.8-flash", 0))])
    core.collect(cfg)
    assert q("SELECT sid, inp, out, cread FROM usage") == [("c3", 10, 20, 30)]
