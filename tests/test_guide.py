"""docs/guide is generated: it has to match the code, and its links have to work."""
import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "guide"


def load():
    spec = importlib.util.spec_from_file_location("build_docs", ROOT / "scripts" / "build_docs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_guide_matches_the_code():
    want = load().build()
    stale = [n for n, text in want.items() if not (GUIDE / n).exists() or (GUIDE / n).read_text() != text]
    assert not stale, "run: python scripts/build_docs.py"
    assert {p.relative_to(GUIDE).as_posix() for p in GUIDE.rglob("*") if p.is_file()} == set(want)


def test_links_and_images_exist():
    for f in GUIDE.glob("*.md"):
        text = f.read_text()
        heads = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}
        for target in re.findall(r'src="(img/[^"]+)"', text) + re.findall(r"\]\(((?:img/)?[\w.-]+\.(?:md|svg))\)", text):
            assert (GUIDE / target).exists(), (f.name, target)
        assert set(re.findall(r"\]\(#([^)]+)\)", text)) <= heads, f.name
