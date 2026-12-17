"""The terminal app: it has to show something at once, however much there is to read."""
import asyncio
import time

from textual.widgets import DataTable, Input

from conftest import fill
from promptempo import core, db
from promptempo.ui.tui import PromptempoApp

TABLES = ("#tools", "#month-table", "#month-days", "#sess-table", "#src-table", "#run-table")


async def until(check, seconds=20):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "it never finished"
        await asyncio.sleep(0.02)


def loaded(app):
    return all(str(next(iter(app.query_one(t, DataTable).columns.values())).label) != "loading" for t in TABLES)


def test_the_frame_is_there_before_the_numbers(home, cfg, monkeypatch):
    """65,000 responses in 30 days, like on a busy computer. First draw within half a second, all of it within about two
    (the limits here leave room for a slow machine), and keys work in between."""
    con = db.connect()
    fill(con, usage=66_000, recent=65_000)
    con.close()
    drawn = {}

    class Timed(PromptempoApp):
        def on_mount(self):
            super().on_mount()
            self.call_after_refresh(lambda: drawn.setdefault("first", time.monotonic()))

    async def run():
        app, start = Timed(cfg), time.monotonic()
        async with app.run_test(size=(140, 45)) as p:
            await until(lambda: "first" in drawn)
            assert not loaded(app)
            assert "loading" in str(app.query_one("#t0").render())
            await p.press("3")                      # the tab that's open is read next
            assert app.query_one("TabbedContent").active == "sessions"
            await until(lambda: loaded(app))
            assert "65,000" not in str(app.query_one("#t0").render()) and "$" in str(app.query_one("#t3").render())
            return drawn["first"] - start, time.monotonic() - start
    first, everything = asyncio.run(run())
    print(f"first draw {first:.2f} s, everything {everything:.2f} s")
    assert first < 1 and everything < 6


def test_searching_waits_for_the_typing_to_stop(used, monkeypatch):
    asked = []
    read = PromptempoApp.read_sessions
    monkeypatch.setattr(PromptempoApp, "read_sessions", lambda self, con: asked.append(self.search) or read(self, con))

    async def run():
        app = PromptempoApp(used)
        async with app.run_test(size=(140, 45)) as p:
            await until(lambda: loaded(app))
            await p.press("3")
            app.query_one("#search", Input).focus()
            await p.press(*"Proj")
            await until(lambda: asked[-1] == "Proj")
            await p.press(*"zzz")
            await until(lambda: app.query_one("#sess-table", DataTable).row_count == 0)
    asyncio.run(run())
    assert asked[0] == "" and asked[-1] == "Projzzz" and len(asked) < 6       # 7 keys. Usually 3, more if the computer is busy


def test_opening_a_session_and_collecting(used):
    with db.connect() as con:
        con.execute("UPDATE sessions SET title='[bold]not markup[/] \x1b[31mred' WHERE sid='s1'")

    async def run():
        app = PromptempoApp(used)
        async with app.run_test(size=(140, 45)) as p:
            await until(lambda: loaded(app))
            await p.press("3")
            table = app.query_one("#sess-table", DataTable)
            assert "[bold]not markup[/] red  · Proj" in {str(c) for i in range(table.row_count) for c in table.get_row_at(i)}
            table.focus()
            await p.press("enter")
            await until(lambda: "prompts 12 ·" in str(app.query_one("#detail").render()))
            runs = app.query_one("#run-table", DataTable).row_count
            await p.press("r")
            await until(lambda: app.query_one("#run-table", DataTable).row_count == runs + 1)
    asyncio.run(run())


def test_an_empty_computer(home, cfg):
    core.collect(cfg)

    async def run():
        app = PromptempoApp(cfg)
        async with app.run_test(size=(80, 24)) as p:
            await until(lambda: loaded(app))
            for key in "12345":
                await p.press(key)
    asyncio.run(run())


def test_leaving_while_it_loads(used):
    async def run():
        app = PromptempoApp(used)
        async with app.run_test() as p:
            await p.press("q")
    asyncio.run(run())
