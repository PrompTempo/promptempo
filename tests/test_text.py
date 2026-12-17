"""Text from logs, files and servers, made safe to show."""
import pytest

from promptempo.text import compact, csv_cell, model_label, money, plain


@pytest.mark.parametrize("raw, clean", [
    ("\x1b[31mred\x1b[0m", "red"), ("\x1b]0;new window title\x07hi", "hi"), ("\x1b]8;;https://evil.example\x1b\\click\x1b]8;;\x1b\\", "click"),
    ("a\x00b\x08c\x7f", "abc"), ("\x9b2J", "2J"), ("one\r\ntwo\tthree", "one two three"), ("gnp\u202e.exe", "gnp.exe"), ("a\u200bb\ufeff", "ab"),
    ("half \ud83d", "half "), ("caf\u00e9 \U0001f469\u200d\U0001f680", "caf\u00e9 \U0001f469\u200d\U0001f680"), (12, "12")])
def test_plain(raw, clean):
    assert plain(raw) == clean
    plain(raw).encode()


@pytest.mark.parametrize("cell", ["=HYPERLINK(1)", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1"])
def test_csv_cells_never_start_a_formula(cell):
    assert csv_cell(cell) == "'" + cell


def test_csv_cells_that_are_fine():
    assert [csv_cell(v) for v in ("a=1", -5, None, "")] == ["a=1", -5, None, ""]


def test_numbers_and_names():
    assert [money(v) for v in (None, 3.2, 412.4, 12_345)] == ["$0.00", "$3.20", "$412", "$12.3K"]
    assert [compact(v) for v in (999, 1000, 188_060, 5.2e9)] == ["999", "1K", "188K", "5.2B"]
    assert [model_label(m) for m in ("claude-opus-5-5", "claude-sonnet-4-20250514", "gpt-6-sol", None)] == ["Opus 5.5", "Sonnet 4", "gpt-6-sol", "Unknown"]
