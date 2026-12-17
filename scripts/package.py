"""Build everything needed to install Promptempo: python scripts/package.py

  dist/promptempo-<version>.zip     the app with installers for Linux, macOS and Windows
  dist/pip/                        a wheel and a source package, for pip and later PyPI

Uploads nothing.
Refuses to finish if the dashboard isn't built, or if a name from this computer ended up in the package.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
NEEDED = ["web/index.html", "web/assets/app.js", "data/icons.json", "data/prices.json", "data/LUCIDE_LICENSE", "data/LITELLM_LICENSE", "share/assets/"]
MARKDOWN = re.compile(r"(README|LICENSE|CHANGELOG)\.md|docs/(protocol|data-contract)\.md|docs/guide/[\w-]+\.md|[\w.-]+\.dist-info/licenses/LICENSE\.md")       # all of it that's meant for readers
TEXT = (".py", ".json", ".js", ".css", ".html", ".svg", ".txt", ".md", "METADATA")

README = """Promptempo {version}

Linux or macOS:   sh install.sh
Windows:          powershell -ExecutionPolicy Bypass -File install.ps1

Then run:         pt ui

It reads the logs your AI coding tools already keep on this computer and shows what that
usage would cost at API prices. Nothing is uploaded unless you ask it to.

Update:           run the installer from a newer download
Remove:           sh install.sh --uninstall      (or install.ps1 -Uninstall)

The first install needs the internet once, for a few Python packages.
"""


def build(out: Path) -> tuple[Path, Path]:
    """(wheel, source package). The wheel is built from the source package, so both are known to work."""
    shutil.rmtree(out, ignore_errors=True)
    cmd = ["uv", "build", "--quiet", "--out-dir", str(out)] if shutil.which("uv") else [sys.executable, "-m", "build", "--outdir", str(out)]
    subprocess.run(cmd, cwd=ROOT, check=True)
    (out / ".gitignore").unlink(missing_ok=True)
    return next(out.glob("*.whl")), next(out.glob("*.tar.gz"))


def contents(path: Path) -> dict[str, bytes]:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as z:
            return {n: z.read(n) for n in z.namelist()}
    with tarfile.open(path) as t:
        return {m.name.split("/", 1)[1]: t.extractfile(m).read() for m in t if m.isfile()}


def check(path: Path) -> list[str]:
    files, root = contents(path), "promptempo/" if path.suffix == ".whl" else "src/promptempo/"
    bad = [f"missing {n}" for n in NEEDED if not any(x.startswith(root + n) for x in files)]
    personal = re.compile(rf"(/home/|/Users/|-home-|-Users-){re.escape(Path.home().name)}\b|{re.escape(str(ROOT.parent))}", re.I)
    bad += [f"{n} contains a path from this computer" for n, b in files.items() if n.endswith((*TEXT, "PKG-INFO")) and personal.search(b.decode("utf-8", "replace"))]
    bad += [f"{n} shouldn't ship" for n in files if re.search(r"\.(db|pem|sqlite|jsonl)$|__pycache__|node_modules|dev-data|^site/|\.dev\.vars", n)]
    bad += [f"{n} isn't a document that ships" for n in files if n.lower().endswith((".md", ".markdown")) and not MARKDOWN.fullmatch(n)]
    return [f"{path.name}: {b}" for b in bad]


if __name__ == "__main__":
    whl, src = build(DIST / "pip")
    if problems := check(whl) + check(src):
        shutil.rmtree(DIST / "pip")
        sys.exit("not packaged:\n  " + "\n  ".join(problems))
    version = whl.name.split("-")[1]
    top, out = f"promptempo-{version}", DIST / f"promptempo-{version}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(whl, f"{top}/{whl.name}")
        for name, mode in (("install.sh", 0o755), ("install.ps1", 0o644)):
            info = zipfile.ZipInfo(f"{top}/{name}", (2026, 1, 1, 0, 0, 0))
            info.external_attr, info.compress_type = (0o100000 | mode) << 16, zipfile.ZIP_DEFLATED
            z.writestr(info, (ROOT / "scripts" / name).read_bytes())
        z.writestr(f"{top}/README.txt", README.format(version=version))
    for f in (out, whl, src):
        print(f"{f}  ({f.stat().st_size / 1e6:.1f} MB)")
