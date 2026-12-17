"""Test isolation: every tool location points into a temporary home, no test reaches the network, opens a browser or
touches this computer's scheduler. Also the made-up logs and helpers that several tests share."""
import datetime as dt
import json
import os
import random
import re
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser

import pytest

from promptempo import core, db, paths
from promptempo.collect import util

LOCAL = ("127.0.0.1", "localhost", "::1")


@pytest.fixture(autouse=True)
def sealed_off(monkeypatch):
    """Fails loudly if something tries to leave. Returns the addresses a browser was asked to open."""
    connect, lookup, run, opened = socket.socket.connect, socket.getaddrinfo, subprocess.run, []

    def only_here(sock, address):
        assert sock.family == getattr(socket, "AF_UNIX", None) or address[0] in LOCAL, f"tried to reach {address}"
        return connect(sock, address)

    def only_local_names(host, *a, **k):
        assert host in LOCAL, f"tried to look up {host}"
        return lookup(host, *a, **k)

    def no_system_tools(argv, *a, **k):
        assert argv[0] not in ("systemctl", "launchctl", "schtasks") and "pip" not in argv, f"tried to run {argv}"
        return run(argv, *a, **k)
    monkeypatch.setattr(socket.socket, "connect", only_here)
    monkeypatch.setattr(socket, "getaddrinfo", only_local_names)
    monkeypatch.setattr(subprocess, "run", no_system_tools)
    for name in ("open", "open_new_tab"):
        monkeypatch.setattr(webbrowser, name, lambda url, *a, **k: opened.append(url) or True)
    return opened


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(paths, "HOME", h)
    monkeypatch.setattr(paths, "SYSTEM", "Linux")           # the made-up logs sit where Linux has them, wherever the tests run
    monkeypatch.setattr(util, "HOME", h)
    for v in list(os.environ):      # where a tool on the real computer was told to keep its files
        if re.match(r"(CLAUDE|ANTHROPIC|CODEX|GEMINI|QWEN|AMP|GOOSE|CRUSH|KIMI|PI|OPENCLAW|OPENCODE|CONTINUE|COPILOT|AIDER)_|(LOCAL)?APPDATA$", v):
            monkeypatch.delenv(v)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(h / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(h / ".local" / "share"))
    pt = tmp_path / "pt"
    pt.mkdir()
    monkeypatch.setenv("PROMPTEMPO_HOME", str(pt))
    (pt / "config.json").write_text(json.dumps({"pricing": {"endpoints": []}, "device": {"name": "test-box"}}))
    return h


@pytest.fixture
def cfg(home):
    from promptempo.config import Config
    return Config()


def jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def q(sql, *a):
    con = db.connect()
    try:
        return con.execute(sql, a).fetchall()
    finally:
        con.close()


def iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat().replace("+00:00", "Z")


T0 = "2026-11-10T12:00:00.000Z"


def claude_rows(sid="s1", cwd="/home/me/Proj"):
    usage = {"input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": 1_000_000,
             "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 1000}}
    base = {"sessionId": sid, "cwd": cwd, "timestamp": T0}
    return [
        {**base, "type": "user", "uuid": "u1", "message": {"role": "user", "content": "fix the bug please"}},
        {**base, "type": "user", "uuid": "u2", "message": {"role": "user", "content": "<command-name>/model</command-name>"}},
        {**base, "type": "user", "uuid": "u3", "isSidechain": True, "message": {"role": "user", "content": "subagent task"}},
        # the same response logged twice while streaming: first with zero usage
        {**base, "type": "assistant", "uuid": "a1", "requestId": "r1",
         "message": {"id": "m1", "model": "claude-opus-5-5", "usage": {"input_tokens": 0, "output_tokens": 0}, "content": []}},
        {**base, "type": "assistant", "uuid": "a2", "requestId": "r1",
         "message": {"id": "m1", "model": "claude-opus-5-5", "usage": usage,
                     "content": [{"type": "tool_use", "id": "tu1", "name": "Bash", "input": {}}]}},
        {**base, "type": "user", "uuid": "u4", "toolUseResult": {}, "message": {"role": "user",
                                                                           "content": [{"type": "tool_result", "tool_use_id": "tu1"}]}},
        {"type": "ai-title", "sessionId": sid, "aiTitle": "Fixing the bug"},
    ]


@pytest.fixture
def used(home, cfg):
    """Two made-up sessions yesterday: one with a 40 minute solo run, one overlapping it."""
    noon = dt.datetime.combine(dt.date.today() - dt.timedelta(days=1), dt.time(12)).timestamp()

    def session(sid, start, prompts, minutes):
        base = {"sessionId": sid, "cwd": str(home / "Proj")}
        rows = [{**base, "type": "user", "uuid": f"{sid}-u{i}", "timestamp": iso(start + i), "promptId": f"{sid}-p{i}", "origin": {"kind": "human"},
                 "message": {"role": "user", "content": "word " * (4 + i * 12)}} for i in range(prompts)]
        rows += [{**base, "type": "assistant", "uuid": f"{sid}-a{m}", "timestamp": iso(start + 60 + m * 60), "requestId": f"{sid}-r{m}",
                  "message": {"id": f"{sid}-m{m}", "model": "claude-opus-5-5", "role": "assistant",
                              "usage": {"input_tokens": 10, "output_tokens": 500, "cache_read_input_tokens": 90_000, "cache_creation_input_tokens": 1000},
                              "content": [{"type": "tool_use", "id": f"{sid}-t{m}", "name": "Bash", "input": {}}]}} for m in range(minutes + 1)]
        jsonl(home / f".claude/projects/Proj/{sid}.jsonl", rows)

    session("s1", noon, 12, 40)
    session("s2", noon + 600, 12, 5)
    core.collect(cfg)
    return cfg


def fill(con, usage=66_000, recent=65_000, sessions=1500, seed=7):
    """Made-up data of the size a busy computer has, straight into the database: `recent` responses in the last 30
    days, the rest over the year before."""
    r, now = random.Random(seed), time.time() - 60
    models = {"claude-code": ("claude-opus-5-5", "claude-sonnet-5-5"), "codex": ("gpt-5.2-codex",), "gemini-cli": ("gemini-3.1-pro",)}
    chats = [(tool := r.choices(list(models), (8, 3, 1))[0], f"{i:08x}", r.choice(models[tool])) for i in range(sessions)]
    uses, msgs, calls, span = [], [], [], {}
    for i in range(usage):
        ts = now - (r.random() * 30 if i < recent else 30 + r.random() * 370) * 86400
        tool, sid, model = r.choice(chats)
        first, last = span.get((tool, sid), (ts, ts))
        span[tool, sid] = min(first, ts), max(last, ts)
        tokens = r.randrange(3000), r.randrange(4000), r.randrange(150_000), r.randrange(9000)
        costs = [n * per for n, per in zip(tokens, (4e-6, 2e-5, 2e-7, 5e-6))]
        uses.append((i, tool, sid, ts, model, *tokens, sum(costs), *costs))
        msgs.append((2 * i, tool, sid, ts, "assistant", None))
        if i % 12 == 0:
            msgs.append((2 * i + 1, tool, sid, ts - 20, "user", r.randrange(5, 900)))
        calls.append((i, tool, sid, ts + 1, r.choice(("Bash", "Read", "Edit", "mcp__x__y"))))
    marks = lambda n: ",".join("?" * n)
    con.executemany(f"INSERT INTO usage(h, tool, sid, ts, model, inp, out, cread, cw5, cost, c_in, c_out, c_cr, c_cw, cw1, device, first_run, last_run) VALUES ({marks(14)},0,'box',1,1)", uses)
    con.executemany(f"INSERT INTO msgs(h, tool, sid, ts, role, chars, device, first_run) VALUES ({marks(6)},'box',1)", msgs)
    con.executemany(f"INSERT INTO toolcalls(h, tool, sid, ts, name, device, first_run) VALUES ({marks(5)},'box',1)", calls)
    con.executemany("INSERT INTO sessions(tool, sid, device, project, title, title_rank, first_ts, last_ts, first_run) VALUES (?,?,'box',?,?,2,?,?,1)",
                    [(t, s, f"Proj{int(s, 16) % 40}", f"Made-up session {s}", *when) for (t, s), when in span.items()])
    con.commit()


@pytest.fixture
def api(used):
    """The local dashboard server, running on made-up data. call(path, body=None, token=..., **headers) -> (status, answer)."""
    from promptempo.ui import server
    httpd, state = server.listen(used, token="test-token")
    threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True).start()

    def call(path, body=None, token="test-token", raw=False, **headers):
        data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}{path}", data=data)
        for k, v in {"X-PT-Token": token, **headers}.items():
            if v:
                req.add_header(k.replace("_", "-"), v)
        try:
            r = urllib.request.urlopen(req)
        except urllib.error.HTTPError as e:
            r = e
        with r:
            answer = r.read()
            return (r.status, answer, r.headers) if raw else (r.status, json.loads(answer or b"{}"))
    call.state, call.port = state, httpd.server_address[1]
    yield call
    httpd.shutdown()
    httpd.server_close()


# ---- minimal protobuf encoder for Antigravity fixtures ----------------------------

def _varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def pb_int(field, v):
    return _varint(field << 3) + _varint(v)


def pb_bytes(field, b):
    if isinstance(b, str):
        b = b.encode()
    return _varint(field << 3 | 2) + _varint(len(b)) + b


def ag_gen(inp, out, cache, model, last_step):
    usage = pb_int(2, inp) + pb_int(3, out) + pb_int(5, cache)
    kv = pb_bytes(1, "last_step_index") + pb_bytes(2, str(last_step))
    return pb_bytes(1, pb_bytes(4, usage) + pb_bytes(19, model) + pb_bytes(20, kv))


def ag_step_meta(ts):
    return pb_bytes(1, pb_int(1, ts) + pb_int(2, 0))


def make_antigravity_db(path, steps, gens, workspace="/home/me/proj"):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE steps(idx integer primary key, step_type integer, status integer, metadata blob);
        CREATE TABLE gen_metadata(idx integer primary key, data blob, size integer);
        CREATE TABLE trajectory_metadata_blob(id text primary key, data blob);""")
    for idx, stype, ts in steps:
        con.execute("INSERT INTO steps VALUES (?,?,0,?)", (idx, stype, ag_step_meta(ts)))
    for idx, data in gens:
        con.execute("INSERT INTO gen_metadata VALUES (?,?,?)", (idx, data, len(data)))
    con.execute("INSERT INTO trajectory_metadata_blob VALUES ('main', ?)", (f'x"file://{workspace}"y'.encode(),))
    con.commit()
    con.close()
