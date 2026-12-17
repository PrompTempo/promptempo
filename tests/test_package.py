"""The package as a whole: one version, one way to the network, no circular imports, and what README.md promises."""
import ast
import importlib.metadata
import importlib.util
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import promptempo
from promptempo import cli, net, privacy

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path(promptempo.__file__).parent
MODULES = sorted(p.relative_to(SOURCE).with_suffix("").as_posix().replace("/", ".") for p in SOURCE.rglob("*.py") if p.name not in ("__init__.py", "__main__.py"))


def test_the_version_has_one_source(cfg):
    """src/promptempo/__init__.py. The package, `pt --version`, the dashboard, requests and the changelog follow it."""
    v = promptempo.__version__
    assert re.fullmatch(r"\d+\.\d+\.\d+", v)
    assert importlib.metadata.version("promptempo") == v and net.USER_AGENT == f"promptempo/{v}"
    assert re.search(r"^## (\S+)$", (ROOT / "CHANGELOG.md").read_text(), re.M).group(1) == v
    said = subprocess.run([sys.executable, "-m", "promptempo", "--version"], capture_output=True, text=True, check=True).stdout
    assert said.strip() == f"promptempo {v}"
    project = (ROOT / "pyproject.toml").read_text()
    assert 'dynamic = ["version"]' in project and v not in project
    assert '"version"' not in (ROOT / "web" / "package.json").read_text()


def test_only_one_module_can_reach_the_internet():
    """Reports, exports and posters have no way to send anything: they don't import what it would take."""
    network = {"urllib.request", "http.client", "requests", "httpx", "smtplib", "ftplib", "socket", "ssl", "asyncio", "xmlrpc.client", "telnetlib", "urllib3", "aiohttp"}
    found = set()
    for f in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or "", *(f"{node.module}.{a.name}" for a in node.names)] if isinstance(node, ast.ImportFrom) else []
            if network & set(names):
                found.add(f.relative_to(SOURCE).as_posix())
    assert found == {"net.py"}, found
    users = {f.relative_to(SOURCE).as_posix() for f in SOURCE.rglob("*.py") if re.search(r"\bnet\.fetch\(", f.read_text(encoding="utf-8"))}
    assert users == {"cloud/client.py", "analysis/pricing.py", "setup/updates.py"}
    for f in users:
        assert f"`src/promptempo/{f}`" in (ROOT / "README.md").read_text()


def test_it_never_looks_at_other_programs():
    """Nor at their environment, or anything else of theirs than the files they keep. Only two modules start a program at all."""
    starts = set()
    for f in SOURCE.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"/proc\b|psutil|\b(lsof|pgrep|ps aux|tasklist|wmic)\b", text), f
        if re.search(r"\bsubprocess\.(run|Popen|check_\w+|call)\b|os\.(system|popen|exec|spawn)", text):
            starts.add(f.relative_to(SOURCE).as_posix())
    assert starts == {"setup/updates.py", "setup/schedule.py"}


def test_every_module_imports_on_its_own():
    """No circular imports: each one can be the first."""
    code = "import importlib, sys\nfor m in sys.argv[1:]:\n    for k in [k for k in sys.modules if k.startswith('promptempo')]: del sys.modules[k]\n    importlib.import_module('promptempo.' + m)"
    done = subprocess.run([sys.executable, "-c", code, *MODULES], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_readme_commands_exist():
    text = (ROOT / "README.md").read_text() + "".join(p.read_text() for p in (ROOT / "docs").rglob("*.md"))
    known = cli.build_parser()._subparsers._group_actions[0].choices
    used = {m.group(1) for m in re.finditer(r"(?:`|^)pt ([a-z]+)", text, re.M)}
    assert len(used) > 20 and used <= set(known), used - set(known)


def test_only_documents_for_readers_ship(tmp_path):
    """Notes and plans stay out of the repository and out of both packages."""
    spec = importlib.util.spec_from_file_location("package", ROOT / "scripts" / "package.py")
    package = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(package)
    skip = {"node_modules", "dist", "build"}
    here = [p.relative_to(ROOT) for p in ROOT.rglob("*.md") if not any(part in skip or part.startswith(".") for part in p.relative_to(ROOT).parts)]
    assert here and not [str(p) for p in here if not package.MARKDOWN.fullmatch(p.as_posix())]
    with zipfile.ZipFile(tmp_path / "x.whl", "w") as z:
        for name in ("promptempo-1.dist-info/licenses/LICENSE.md", "promptempo/plan.md", "docs/guide/levels.md", "docs/names.md", "NOTES.MD"):
            z.writestr(name, "x")
    assert sorted(x.split(": ")[1].split(" isn't")[0] for x in package.check(tmp_path / "x.whl") if "document" in x) == ["NOTES.MD", "docs/names.md", "promptempo/plan.md"]


def test_nothing_private_is_in_the_repository():
    """No addresses, home folders, keys or recorded usage. Examples use made-up people, and domains that can't exist."""
    skip, found = {"node_modules", "dist", "build", "dev-data", "__pycache__"}, []
    for p in ROOT.rglob("*"):
        parts = p.relative_to(ROOT).parts
        if any(x in skip or (x.startswith(".") and x != ".github") for x in parts) or not p.is_file() or p.name == "package-lock.json" or p.suffix == ".ttf":
            continue
        text = p.read_bytes().decode("utf-8", "replace")
        found += [f"{p}: {m}" for m in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text) if not m.endswith(".example")]
        found += [f"{p}: {m}" for m in re.findall(r"[/-](?:home|Users)[/-](\w+)", text) if m not in ("me", "you")]
        found += [f"{p}: {m}" for m in re.findall(r"BEGIN [A-Z ]*PRIVATE KEY|ptk_[\w-]{60,}", text)]
        found += [str(p)] if p.suffix in (".db", ".sqlite", ".jsonl", ".pem", ".key", ".env") else []
    assert not found


def test_what_goes_online_is_listed():
    online = (ROOT / "README.md").read_text().split("## What goes online")[1].split("\n## ")[0]
    assert "price list" in online and "`pt update`" in online
    assert "pt update" in " ".join(privacy.ONLINE.values())


def test_readme_works_away_from_the_repository():
    """PyPI shows it too, where a relative link or picture leads nowhere."""
    targets = re.findall(r"\]\(([^)]+)\)|(?:src|href)=\"([^\"]+)\"", (ROOT / "README.md").read_text())
    assert len(targets) > 3 and all("".join(t).startswith("https://") for t in targets)
    source = "https://github.com/PrompTempo/promptempo"
    for path in re.findall(source + r"/blob/HEAD/([\w./-]+)", (ROOT / "README.md").read_text() + (ROOT / "pyproject.toml").read_text()):
        assert (ROOT / path).is_file(), path


def test_the_commercial_option_is_only_in_the_readme():
    files = [ROOT / "LICENSE.md", ROOT / "pyproject.toml", *(p for p in SOURCE.rglob("*") if p.suffix in (".py", ".json", ".html"))]
    assert not [str(f) for f in files if "commercial" in f.read_text(encoding="utf-8").lower()]
    assert 'license = "LGPL-3.0-or-later"' in (ROOT / "pyproject.toml").read_text()
