"""What every picture is drawn on: the canvas, its two themes, and the few pieces that all of them share.

Drawn at twice the size and scaled down, so edges are smooth on every system without a browser.
"""
from __future__ import annotations

import datetime as dt
import io
from importlib import resources

from PIL import Image, ImageDraw, ImageFont

from .. import brand, icons

THEMES = {
    "dark": dict(bg="#0e1013", bg2="#151a21", card="#171b21", ink="#f2f3f5", ink2="#b7bcc6", muted="#7f8591", grid="#262a30",
                 series=brand.SERIES_DARK, seq=["#1d2126", "#0d366b", "#184f95", "#256abf", "#3987e5", "#6da7ec", "#9ec5f4", "#cde2fb"],
                 accent="#3987e5"),
    "light": dict(bg="#f4f5f7", bg2="#e9eef6", card="#fcfcfd", ink="#0e1116", ink2="#4b5260", muted="#7d8491", grid="#e2e5ea",
                  series=brand.SERIES_LIGHT, seq=["#eceef2", "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"],
                  accent="#2a78d6"),
}
S = 2   # supersampling factor


def _font_path(name):
    return str(resources.files("promptempo").joinpath(f"share/assets/{name}"))


class Canvas:
    def __init__(self, w, h, theme):
        self.w, self.h, self.t = w, h, THEMES.get(theme, THEMES["dark"])
        self.img = Image.new("RGB", (w * S, h * S), self.t["bg"])
        self.d = ImageDraw.Draw(self.img)
        self._fonts = {}

    def font(self, size, weight="Regular", mono=False):
        k = (size, weight, mono)
        if k not in self._fonts:
            if mono:
                f = ImageFont.truetype(_font_path("IBMPlexMono-Medium.ttf" if weight != "Regular" else "IBMPlexMono-Regular.ttf"), size * S)
            else:
                f = ImageFont.truetype(_font_path("IBMPlexSans-Variable.ttf"), size * S)
                try:
                    f.set_variation_by_name(weight)
                except (OSError, ValueError):
                    pass
            self._fonts[k] = f
        return self._fonts[k]

    def text(self, xy, s, size, color=None, weight="Regular", mono=False, anchor="la"):
        self.d.text((xy[0] * S, xy[1] * S), s, font=self.font(size, weight, mono), fill=color or self.t["ink"], anchor=anchor)

    def width(self, s, size, weight="Regular", mono=False):
        return self.d.textlength(s, font=self.font(size, weight, mono)) / S

    def rect(self, x, y, w, h, fill, r=0):
        box = [x * S, y * S, (x + w) * S, (y + h) * S]
        if r:
            self.d.rounded_rectangle(box, radius=r * S, fill=fill)
        else:
            self.d.rectangle(box, fill=fill)

    def bar_up(self, x, y, w, h, fill, r=4):
        """Bar anchored at the bottom with rounded top corners only."""
        if h <= 0:
            return
        if h < 2 * r or h < 3:      # too short for rounded corners
            self.rect(x, y, w, max(h, 0.75), fill)
            return
        r = min(r, w / 2, h)
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], radius=r * S, fill=fill, corners=(True, True, False, False))

    def gradient(self):
        """Soft vertical wash behind the header."""
        top = Image.new("RGB", (1, 2), self.t["bg2"])
        top.putpixel((0, 1), tuple(int(self.t["bg"][i:i + 2], 16) for i in (1, 3, 5)))
        band = top.resize((self.w * S, int(self.h * 0.45) * S), Image.BILINEAR)
        self.img.paste(band, (0, 0))

    def logo(self, x, y, size):
        """The gauge mark: arcs plus needle, drawn natively so it stays crisp."""
        s = size / 64
        self.rect(x, y, size, size, "#0e1116", r=14 * s)
        box = [(x + 14 * s) * S, (y + 26 * s) * S, (x + 50 * s) * S, (y + 62 * s) * S]
        self.d.arc(box, 180, 360, fill="#3987e5", width=int(5 * s * S))
        self.d.arc(box, 180, 236, fill="#1baf7a", width=int(5 * s * S))
        cx, cy = x + 32 * s, y + 44 * s
        self.d.line([(cx * S, cy * S), ((x + 43 * s) * S, (y + 30 * s) * S)], fill="#f2f3f5", width=int(4 * s * S))
        r = 4.5 * s
        self.d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill="#f2f3f5")

    def png(self) -> bytes:
        out = self.img.resize((self.w, self.h), Image.LANCZOS)
        buf = io.BytesIO()
        out.save(buf, "PNG", optimize=True)
        return buf.getvalue()


# ---- shared pieces ---------------------------------------------------------------------

def short_date(d: dt.date) -> str:
    return f"{d:%b} {d.day}"            # %-d doesn't exist on Windows


def at_handle(handle: str) -> str:
    return f"@{handle.lstrip('@')}"


def icon(cv: Canvas, name, cx, cy, size, color, width=1.6):
    """A line icon centered on a point. Round caps come from dots at each end."""
    k, w = size / 24, width * size / 24
    for line in icons.strokes(name):
        pts = [((cx + (x - 12) * k) * S, (cy + (y - 12) * k) * S) for x, y in line]
        if len(pts) > 1:
            cv.d.line(pts, fill=color, width=max(1, round(w * S)), joint="curve")
        for x, y in (pts[0], pts[-1]):
            cv.d.ellipse([x - w * S / 2, y - w * S / 2, x + w * S / 2, y + w * S / 2], fill=color)


def wrap(cv: Canvas, s, size, width, weight="Regular") -> list[str]:
    """Split text into lines that fit a width."""
    lines, cur = [], ""
    for w in s.split():
        if cur and cv.width(f"{cur} {w}", size, weight) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + [cur]


def fit(cv: Canvas, s, size, width, weight) -> float:
    """The largest size, up to the given one, at which the text fits a width."""
    while size > 24 and cv.width(s, size, weight) > width:
        size -= 2
    return size


def stats_grid(cv: Canvas, x, y, w, stats, cols, size, pitch):
    """Numbers with a label under each."""
    for i, (label, value) in enumerate(stats):
        cx, cy = x + (i % cols) * w / cols, y + i // cols * pitch
        cv.text((cx, cy), value, size, weight="SemiBold")
        cv.text((cx, cy + size * 1.28), label, max(15, size * 0.42), cv.t["ink2"])


def top(cv: Canvas, label: str, handle: str | None, margin: float, size: float):
    """The mark and name on the left; whose it is, or else what it covers, on the right."""
    cv.logo(margin, margin, size)
    cv.text((margin + size * 1.28, margin + size / 2), brand.DISPLAY, size * 0.52, weight="SemiBold", anchor="lm")
    cv.text((cv.w - margin, margin + size / 2), at_handle(handle) if handle else label, size * 0.46, cv.t["ink" if handle else "ink2"], weight="Medium", anchor="rm")
