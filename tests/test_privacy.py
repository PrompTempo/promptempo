"""Turning a privacy setting off removes what was stored, and keeps it out from then on."""
from conftest import claude_rows, jsonl, q
from promptempo import accounts, core, db, paths, privacy
from promptempo.cli import main
from promptempo.config import Config


def test_privacy_scrub(home, cfg):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    core.collect(cfg)
    for k in ("store_titles", "store_projects", "store_project_paths", "store_prompt_lengths", "store_tool_names"):
        cfg.set(f"privacy.{k}", False)
    cfg.save()
    con = db.connect()
    privacy.scrub(con, cfg)
    con.close()
    (title, proj, path), = q("SELECT title, project, project_path FROM sessions")
    assert title is None and proj.startswith("project-") and path is None
    assert q("SELECT chars FROM msgs WHERE role='user'") == [(None,)]
    assert q("SELECT name FROM toolcalls") == [("(hidden)",)]
    # new data respects the settings too
    jsonl(home / ".claude/projects/-home-me-Other/s2.jsonl", claude_rows("s2", "/home/me/Other"))
    core.collect(Config())
    assert q("SELECT title, project_path FROM sessions WHERE sid='s2'") == [(None, None)]


def two_accounts(home, cfg, **hidden):
    jsonl(home / ".claude/projects/-home-me-Proj/s1.jsonl", claude_rows())
    jsonl(home / ".claude/projects/-home-me-Proj/s2.jsonl", [{**r, "requestId": "r2", "uuid": f"x{i}"} for i, r in enumerate(claude_rows("s2"))])
    jsonl(paths.auth_log(), [{"tool": "claude-code", "sid": s, "ts": 1, "src": "API key", "fp": f"key:{s}", "account": None, "how": "hook"} for s in ("s1", "s2")])
    core.collect(cfg)
    accounts.update(cfg, "key:s1", name="Secret client", share=False)
    accounts.update(cfg, "key:s2", sync=True)
    cfg.save()


def counted(purpose):
    con = db.connect()
    try:
        return accounts.scoped(con, Config(), purpose).execute("SELECT count(*) FROM sessions").fetchone()[0]
    finally:
        con.close()


def test_a_hidden_account_stays_hidden_without_the_hashes(home, cfg):
    two_accounts(home, cfg)
    assert (counted("share"), counted("sync")) == (1, 1)
    main(["privacy", "set", "auth_fingerprints", "off"])
    assert q("SELECT count(*) FROM auth") == [(0,)]
    assert (counted("share"), counted("sync")) == (0, 0)            # nobody can tell them apart now, so neither goes out


def test_nothing_is_left_in_what_was_worked_out(home, cfg):
    two_accounts(home, cfg)
    core.payload(Config())
    assert q("SELECT count(*) FROM meta WHERE k LIKE 'insights:%' AND v LIKE '%key:s1%'") != [(0,)]
    main(["privacy", "set", "auth_fingerprints", "off"])
    assert q("SELECT count(*) FROM meta WHERE v LIKE '%key:s%'") == [(0,)]
