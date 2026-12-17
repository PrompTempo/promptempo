"""The database: who can read it, upgrades, and never touching another tool's."""
import os
import sqlite3
import sys
import stat

import pytest

from conftest import claude_rows, jsonl, q
from promptempo import core, db, paths

posix = pytest.mark.skipif(os.name != "posix", reason="file modes")


def mode(p):
    return stat.S_IMODE(p.stat().st_mode)


@posix
def test_only_you_can_read_it(home, cfg):
    old = os.umask(0)
    try:
        con = db.connect()
        con.execute("INSERT INTO meta VALUES ('x', 'y')")
        con.commit()
        cfg.set("share.handle", "ghostshift")
        cfg.save()
        for p in paths.data_dir().iterdir():
            assert mode(p) == 0o600, p.name
        assert mode(paths.data_dir()) == 0o700
        con.close()
    finally:
        os.umask(old)


@posix
def test_private_files_replace_what_was_there(tmp_path):
    target, link = tmp_path / "somebody-elses", tmp_path / "v" / "secret"
    target.write_text("keep")
    link.parent.mkdir()
    link.symlink_to(target)
    paths.write_private(link, "new")
    assert target.read_text() == "keep" and link.read_text() == "new" and mode(link) == 0o600 and not link.is_symlink()
    assert [p.name for p in link.parent.iterdir()] == ["secret"]


def test_a_database_from_a_newer_version_is_left_alone(home):
    db.connect().execute("UPDATE meta SET v='999' WHERE k='schema'").connection.commit()
    with pytest.raises(SystemExit, match="newer version"):
        db.connect()


def test_a_database_that_lost_something_is_put_right(home, cfg):
    """No schema number, another view, a missing index."""
    jsonl(home / ".claude/projects/p/s1.jsonl", claude_rows())
    core.collect(cfg)
    before = q("SELECT * FROM usage"), q("SELECT * FROM sessions")
    con = db.connect()
    con.executescript("DELETE FROM meta WHERE k='schema'; DROP VIEW daily; CREATE VIEW daily AS SELECT 1 AS old; DROP INDEX msgs_ts;")
    con.close()
    assert q("SELECT day FROM daily") and q("SELECT v FROM meta WHERE k='schema'") == [("1",)]
    core.collect(cfg)
    assert (q("SELECT * FROM usage"), q("SELECT * FROM sessions")) == before


def their_db(path, wal):
    con = sqlite3.connect(path)
    con.execute(f"PRAGMA journal_mode={'WAL' if wal else 'DELETE'}")
    con.execute("CREATE TABLE t(x)")
    con.execute("INSERT INTO t VALUES (1)")
    con.commit()
    return con


@pytest.mark.parametrize("wal", [True, False])
def test_reading_another_tools_database_leaves_no_trace(tmp_path, wal):
    path = tmp_path / f"tool's #1 db{'' if sys.platform == 'win32' else '?'}.sqlite"           # Windows allows no ? in a name
    their_db(path, wal).close()
    before = path.read_bytes(), path.stat().st_mtime_ns
    con = db.open_readonly(path, theirs=True)
    assert con.execute("SELECT x FROM t").fetchall() == [(1,)]
    with pytest.raises(sqlite3.OperationalError):
        con.execute("INSERT INTO t VALUES (2)")
    assert [p.name for p in tmp_path.iterdir()] == [path.name]
    con.close()
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_what_the_tool_has_not_checkpointed_yet_is_seen(tmp_path):
    theirs = their_db(tmp_path / "open.db", True)
    con = db.open_readonly(tmp_path / "open.db", theirs=True)
    assert con.execute("SELECT x FROM t").fetchall() == [(1,)]
    theirs.execute("INSERT INTO t VALUES (2)")          # reading doesn't get in its way
    theirs.commit()
    con.close()
    theirs.close()
