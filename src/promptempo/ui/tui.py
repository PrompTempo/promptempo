"""Terminal app (`pt tui`): overview, months, sessions, sources and runs, with live collection.

The frame is drawn before anything is read. A worker with its own database connection then fills the tabs, the one
you're looking at first, so keys always work. Everything below that touches the database runs in a worker.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import threading

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import DataTable, Footer, Header, Input, Sparkline, Static, TabbedContent, TabPane
from textual.worker import get_current_worker

from .. import brand, core, db
from ..analysis import summary
from ..analysis.periods import period, resolve_range
from ..collect import tool_names
from ..config import Config
from ..text import cents, plain

TYPING = 0.2            # seconds without a key before a search starts


def cells(*vals) -> list[Text]:
    """Table cells as plain Text, so titles or paths containing [brackets] aren't read as markup."""
    return [Text(plain(v)) for v in vals]


def _database():
    return contextlib.closing(db.connect())


class Tile(Static):
    DEFAULT_CSS = """
    Tile { border: round $primary-darken-2; padding: 0 1; height: 5; width: 1fr; }
    """

    def show(self, label, value, sub=""):
        self.update(Text.assemble((label + "\n", "dim"), (value + "\n", "bold"), (sub, "dim")))


class PromptempoApp(App):
    TITLE = brand.DISPLAY
    SUB_TITLE = brand.TAGLINE
    CSS = """
    #tiles { height: 5; }
    #spark-label { color: $text-muted; margin-top: 1; }
    Sparkline { height: 4; margin-bottom: 1; }
    DataTable { height: 1fr; }
    #detail { height: auto; max-height: 14; border: round $primary-darken-2; padding: 0 1; margin-top: 1; }
    #month-days { height: 1fr; margin-top: 1; }
    Input { margin-bottom: 1; }
    """
    TABS = ["overview", "months", "sessions", "sources", "runs"]
    BINDINGS = [
        Binding("r", "collect", "Collect now"),
        Binding("u", "open_ui", "Web dashboard"),
        *(Binding(str(i), f"tab('{t}')", t.title(), show=False) for i, t in enumerate(TABS, 1)),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg, self.names = cfg, tool_names()
        self.open_tab, self.search = "overview", ""
        self._typing = None
        self._ui_started = False

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with TabbedContent(initial="overview"):
            with TabPane("Overview [1]", id="overview"):
                with VerticalScroll():
                    with Horizontal(id="tiles"):
                        for i in range(5):
                            yield Tile(id=f"t{i}")
                    yield Static("Cost per day, last 60 days", id="spark-label")
                    yield Sparkline([], id="spark")
                    yield DataTable(id="tools", cursor_type="row")
            with TabPane("Months [2]", id="months"):
                with Vertical():
                    yield DataTable(id="month-table", cursor_type="row")
                    yield DataTable(id="month-days", cursor_type="row")
            with TabPane("Sessions [3]", id="sessions"):
                with Vertical():
                    yield Input(placeholder="search titles, projects, ids…", id="search")
                    yield DataTable(id="sess-table", cursor_type="row")
                    yield Static("", id="detail")
            with TabPane("Sources [4]", id="sources"):
                yield DataTable(id="src-table", cursor_type="row")
            with TabPane("Runs [5]", id="runs"):
                yield DataTable(id="run-table", cursor_type="row")
        yield Footer()

    def on_mount(self):
        for label, i in (("Today", 0), ("Last 7 days", 1), ("Last 30 days", 2), ("All time", 3), ("Streak / cache", 4)):
            self.query_one(f"#t{i}", Tile).show(label, "–", "loading")
        for t in self.query(DataTable):
            t.add_column("loading")
        self.load()

    # ---- loading -----------------------------------------------------------------------

    @work(thread=True, exclusive=True, group="load")
    def load(self):
        """Read every tab, whichever one is open at that moment first."""
        left, me = list(self.TABS), get_current_worker()
        with _database() as con:
            while left and not me.is_cancelled:
                tab = self.open_tab if self.open_tab in left else left[0]
                left.remove(tab)
                show, data = getattr(self, f"show_{tab}"), getattr(self, f"read_{tab}")(con)
                if not me.is_cancelled:
                    self.call_from_thread(show, data)

    @on(TabbedContent.TabActivated)
    def tab_opened(self, ev):
        self.open_tab = ev.pane.id

    def fill(self, table: str, columns: list[str], rows, keys=None):
        t = self.query_one(table, DataTable)
        t.clear(columns=True)
        t.add_columns(*columns)
        for i, r in enumerate(rows):
            t.add_row(*cells(*r), key=keys[i] if keys else None)

    def read_overview(self, con):
        tiles = []
        for r, label in (("1d", "Today"), ("7d", "Last 7 days"), ("30d", "Last 30 days"), ("all", "All time")):
            cost, n, prompts = summary.totals(con, *resolve_range(r)[:2])
            tiles.append((label, cents(cost), f"{prompts:,} prompts · {n:,} resp"))
        p = period(con, *resolve_range("30d")[:2])
        tiles.append(("Streak / cache", f"{p['longest_streak']} days", f"cache hit {(p['cache_hit_rate'] or 0) * 100:.0f}%"))
        return tiles, summary.cost_per_day(con, 60), p["tools"]

    def show_overview(self, data):
        tiles, daily, tools = data
        for i, t in enumerate(tiles):
            self.query_one(f"#t{i}", Tile).show(*t)
        self.query_one("#spark", Sparkline).data = daily
        self.fill("#tools", ["Tool (last 30 days)", "Cost", "Responses", "Prompts"],
                  [(t["name"], cents(t["cost"]), f"{t['responses']:,}", f"{t.get('prompts', 0):,}") for t in tools])

    def read_months(self, con):
        return sorted(summary.by_period(con, "month").items(), reverse=True)

    def show_months(self, months):
        self.fill("#month-table", ["Month", "Cost", "Prompts", "Responses", "Tool calls", "Active days", "Top model"],
                  [(m, cents(v["cost"]), f"{v['prompts']:,}", f"{v['n']:,}", f"{v['calls']:,}", v["days"], v["top_model"]) for m, v in months], [m for m, _ in months])
        if not months:
            self.show_days("no data yet", {})

    def show_days(self, month, days):
        self.fill("#month-days", [f"Day ({month})", "Cost", "Prompts", "Responses", "Tool calls"],
                  [(dt.date.fromisoformat(d).strftime("%a %b ") + str(int(d[8:])), cents(v["cost"]), f"{v['prompts']:,}", f"{v['n']:,}", f"{v['calls']:,}")
                   for d, v in sorted(days.items(), reverse=True)])

    @on(DataTable.RowHighlighted, "#month-table")
    def month_picked(self, ev):
        if ev.row_key and ev.row_key.value:
            self.load_days(ev.row_key.value)

    @work(thread=True, exclusive=True, group="days")
    def load_days(self, month):
        self._then(self.show_days, month, lambda con: summary.by_period(con, "day", month=month))

    def _then(self, show, first, read):
        """In a worker: read, and show it unless something newer was asked for in the meantime."""
        with _database() as con:
            data = read(con)
        if not get_current_worker().is_cancelled:
            self.call_from_thread(show, first, data)

    # ---- sessions ------------------------------------------------------------------------

    def read_sessions(self, con):
        search = self.search
        return search, summary.sessions(con, search)

    def show_sessions(self, found):
        search, rows = found
        if search != self.search:           # something else was typed since
            return
        self.fill("#sess-table", ["Session", "Tool", "Last active", "Prompts", "Responses", "Tool calls", "Cost"],
                  [(((r["title"] or "untitled")[:44] + "  · " + (r["project"] or "—"))[:62], self.names.get(r["tool"], r["tool"]), r["last_active"] or "", f"{r['prompts']:,}",
                    f"{r['responses']:,}", f"{r['tool_calls']:,}", cents(r["cost"])) for r in rows], [f"{r['tool']}\t{r['sid']}" for r in rows])

    @on(Input.Changed, "#search")
    def typing(self, ev):
        text = ev.value.strip()
        if text == self.search:
            return
        self.search = text
        if self._typing:
            self._typing.stop()
        self._typing = self.set_timer(TYPING, self.find)

    @work(thread=True, exclusive=True, group="search")
    def find(self):
        self._then(lambda _, found: self.show_sessions(found), None, self.read_sessions)

    @on(DataTable.RowHighlighted, "#sess-table")
    def session_picked(self, ev):
        if ev.row_key and ev.row_key.value:
            self.read_one_session(*ev.row_key.value.split("\t", 1))

    @work(thread=True, exclusive=True, group="session")
    def read_one_session(self, tool, sid):
        self._then(lambda _, s: self.show_session(s), None, lambda con: summary.session(con, tool, sid))

    def show_session(self, s):
        if not s:
            return
        self.query_one("#detail", Static).update(Text.assemble(
            (s["title"], "bold"), "\n",
            (f"{self.names.get(s['tool'], s['tool'])} · {s['project']}" + (f" · {s['path']}" if s["path"] else "") + f" · {s['sid']}\n", "dim"),
            f"{s['started']} → {s['last']}  ({s['hours']:.1f} h)   prompts {s['prompts']:,} · replies {s['replies']:,} · responses {s['responses']:,} · tool calls {s['tool_calls']:,} · ",
            (cents(s["cost"]), "bold"), "\n",
            ("models: ", "dim"), ", ".join(f"{m[0]} {cents(m[-1])}" for m in s["models"][:4]) or "–", "\n",
            ("tools:  ", "dim"), ", ".join(f"{name} ×{n}" for name, n in s["calls"][:6]) or "–"))

    # ---- sources and runs ------------------------------------------------------------------

    def read_sources(self, con):
        return summary.source_rows(core.detect(self.cfg))

    def show_sources(self, rows):
        self.fill("#src-table", ["Tool", "Status", "Location", "Files", "Notes"],
                  [(name, status, r["path"] + (f" (device {r['device']})" if r.get("device") else ""), r["files"], notes) for name, status, r, notes in rows])

    def read_runs(self, con):
        return summary.runs(con, 200)

    def show_runs(self, rows):
        self.fill("#run-table", ["Run", "When", "Took", "Files read", "+Responses", "+Messages", "+Cost", "Total"],
                  [(f"#{r['id']}", f"{dt.datetime.fromtimestamp(r['started']):%Y-%m-%d %H:%M}", f"{r['finished'] - r['started']:.1f}s", f"{r['files_read']:,}/{r['files_seen']:,}",
                    f"{r['new_usage']:,}", f"{r['new_msgs']:,}", cents(r["new_cost"]), cents(r["total_cost"])) for r in rows])

    # ---- actions ---------------------------------------------------------------------------

    def action_tab(self, tab):
        self.query_one(TabbedContent).active = self.open_tab = tab

    @work(thread=True, exclusive=True, group="collect")
    def action_collect(self):
        self.call_from_thread(self.notify, "collecting…", timeout=2)
        self.cfg = Config(self.cfg.path)            # `pt privacy set` in another window counts here too
        s = core.collect(self.cfg)
        self.call_from_thread(self.load)
        self.call_from_thread(self.notify, f"+{cents(s['new_cost'])} · +{s['new_usage']:,} responses · "
                                           f"{s['files_read']} of {s['files_seen']} files read", timeout=6)

    def action_open_ui(self):
        if self._ui_started:
            self.notify("dashboard already running; see the URL notification")
            return
        from .server import serve
        self._ui_started = True

        def ready(url):
            self.call_from_thread(self.notify, f"dashboard: {url}", timeout=15)
        threading.Thread(target=serve, args=(self.cfg,), kwargs={"open_browser": True, "on_ready": ready}, daemon=True).start()


def run(cfg: Config):
    PromptempoApp(cfg).run()
