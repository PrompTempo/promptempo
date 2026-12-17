"""Opening the dashboard, the terminal app, and taking the data out: ui, tui, export."""
from __future__ import annotations

import datetime as dt
import errno
import json
import sys
import webbrowser

from .. import core, db
from ..text import size
from ..ui import export
from .output import err, fail, out, safe, write


def cmd_ui(a, cfg):
    from ..ui.server import serve
    if not export.web_built():
        err.print("[yellow]note:[/] the web app isn't built in this install; serving the API with a placeholder page")
    if not a.no_collect:
        with out.status("collecting…"):
            core.collect(cfg)

    def ready(url):
        out.print(f"Dashboard: [bold]{safe(url)}[/]\n[dim]local only (127.0.0.1). The link holds the key to it, so don't share it. Ctrl+C to stop.[/]")
    try:
        serve(cfg, port=a.port, open_browser=not a.no_open, on_ready=ready)
    except (OSError, OverflowError) as e:
        if isinstance(e, OSError) and e.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise
        fail(f"port {a.port} is in use or not allowed. Leave out --port to have a free one picked")


def cmd_tui(a, cfg):
    from ..ui.tui import run
    run(cfg)


def cmd_export(a, cfg):
    if a.kind == "html":
        if not export.web_built():
            fail("the web app isn't built (run `npm run build` in web/)")
        file = write(a.output or f"promptempo-{dt.date.today()}.html", export.html(core.payload(cfg)))
        out.print(f"wrote {safe(file)} ({size(file.stat().st_size)}): open it in any browser, works offline\n"
                  "[dim]it holds your session titles and project names, so mind who you give it to[/]")
        if a.open:
            webbrowser.open(file.resolve().as_uri())
        return
    data = json.dumps(core.payload(cfg), separators=(",", ":")) if a.kind == "json" else export.table_csv(db.connect(), a.table)
    if a.output:
        out.print(f"wrote {safe(write(a.output, data))}")
    else:
        if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")        # it goes into a file, so every title fits on Windows too
        sys.stdout.write(data)


def add(command):
    s = command("ui", cmd_ui, "open the dashboard in your browser (local server)")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-open", action="store_true")
    s.add_argument("--no-collect", action="store_true")
    command("tui", cmd_tui, "terminal app")
    s = command("export", cmd_export, "export the dashboard (html), the data (json) or a table (csv)")
    s.add_argument("kind", choices=["html", "json", "csv"])
    s.add_argument("-o", "--output")
    s.add_argument("--table", default="daily", help="csv: table or view name")
    s.add_argument("--open", action="store_true")
