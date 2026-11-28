"""Figures for the Excel report, drawn here as PNG (Pillow), so every label is where we put it.

Excel's own charts place labels by themselves -- the first version of the
sequence charts came out with "Series1; Td2; 300" and the header row as a
category.  These are pictures of the data, laid out by hand:

  sequence_ladder   A's events top to bottom on the left, B's on the right,
                    each signal joined to itself: straight = same order,
                    crossing (red) = the order changed; Td to the next event
                    between the rows of each side.
  timing_dumbbell   one row per signal: when it fired after the reference
                    in A and in B, joined; red when that Δt does not match.

Text is always in ink colours; A/B and matched/differs ride the marks (the
dataviz rule), and "differs" is also said in words.  Sizes are drawn at 2x
and the image is placed at half size, so it is sharp on a laptop screen.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from app.constants import C

X = C.excel
S = 2                                            # drawn at 2x, shown at 1x
INK, MUTED, LINE, BG = "#1F3140", "#5F7080", "#D5DDE3", "#FFFFFF"
A_COL, B_COL = "#" + X.chart_a, "#" + X.chart_b
BAD, SAME = "#" + X.chart_bad, "#" + X.chart_same


# The PC's own sans first (it has −, Δ, →, ·, µ); Pillow's built-in font has none
# of those, so with it the text falls back to plain ASCII rather than boxes.
FONTS = ("segoeui.ttf", "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
         "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf",
         "/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf")
ASCII = {"−": "-", "Δ": "d", "→": "->", "·": "-", "µ": "u"}
_found: list = []


def _font(px: float) -> ImageFont.FreeTypeFont:
    if not _found:
        for name in FONTS:
            try:
                ImageFont.truetype(name, 12)
                _found.append(name)
                break
            except OSError:
                continue
        else:
            _found.append(None)
    if _found[0] is None:
        return ImageFont.load_default(size=round(px * S))
    return ImageFont.truetype(_found[0], round(px * S))


def _t(text: str) -> str:
    """Text as the font can draw it."""
    if _found and _found[0] is None:
        for k, v in ASCII.items():
            text = text.replace(k, v)
    return text


def auto_time(seconds: float | None, signed: bool = False) -> str:
    """3 significant digits in the unit that suits the value: 1.07 µs, 9.25 ms, 0 s."""
    if seconds is None:
        return "—"
    a = abs(seconds)
    for scale, unit in ((1.0, "s"), (1e-3, "ms"), (1e-6, "µs"), (1e-9, "ns")):
        if a >= scale or scale == 1e-9:
            break
    if a == 0:
        scale, unit = 1e-3, "ms"
    v = seconds / scale
    s = f"{v:+.3g}" if signed else f"{v:.3g}"
    return f"{s} {unit}"


def _w(d: ImageDraw.ImageDraw, text: str, f) -> float:
    return d.textlength(_t(text), font=f)


class _Draw:
    """ImageDraw whose text() goes through _t()."""

    def __init__(self, img):
        self.d = ImageDraw.Draw(img)

    def text(self, xy, text, **kw):
        self.d.text(xy, _t(text), **kw)

    def textlength(self, text, font):
        return self.d.textlength(_t(text), font=font)

    def __getattr__(self, k):
        return getattr(self.d, k)


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "PNG", dpi=(144, 144))
    return out.getvalue()


def time_text(seconds: float | None, unit_scale: float, unit: str, signed: bool = False) -> str:
    if seconds is None:
        return "—"
    v = seconds / unit_scale
    a = abs(v)
    digits = 0 if a >= 100 else 1 if a >= 10 else 2 if a >= 1 else 3 if a >= 0.1 else 4
    s = f"{v:+.{digits}f}" if signed else f"{v:.{digits}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return f"{s} {unit}"


@dataclass
class Item:
    key: int
    name: str
    dt: float | None


def sequence_ladder(a: list[Item], b: list[Item] | None, moved: set[int], lost: set[int], extra: set[int],
                    unit_scale: float, unit: str, title: str) -> bytes:
    """A and B side by side, one line per signal.  `moved`: keys whose order changed (drawn red).

    b=None: one capture, its sequence alone (no B column, no lines).
    """
    single = b is None
    b = b or []
    n = max(len(a), len(b), 1)
    row, top = 64 * S, 118 * S
    w = 980 * S
    h = top + n * row + 96 * S
    img = Image.new("RGB", (w, h), BG)
    d = _Draw(img)
    f_title, f_head, f_name, f_small = _font(19), _font(13), _font(15), _font(12)
    xa, xb = 400 * S, 580 * S                      # the two columns' inner edges (dots)

    d.text((24 * S, 18 * S), title, fill=INK, font=f_title)
    changed = bool(moved or lost or extra)
    sub = ("Events in the order they happened after the reference." if single else
           "The order changed: red lines cross where signals swapped places." if moved else
           "Same order in A and B." if not changed else "Same order for the signals in both; some are missing on one side.")
    d.text((24 * S, 48 * S), sub, fill=BAD if changed and not single else MUTED, font=f_head)
    if not single:
        d.text((xa - _w(d, "A · baseline", f_head), 82 * S), "A · baseline", fill=INK, font=f_head)
        d.text((xb, 82 * S), "B · new", fill=INK, font=f_head)
        d.line([(xa, 104 * S), (xa - 150 * S, 104 * S)], fill=A_COL, width=3 * S)
        d.line([(xb, 104 * S), (xb + 150 * S, 104 * S)], fill=B_COL, width=3 * S)

    y = lambda k: top + k * row + row // 2           # noqa: E731
    pos_a = {it.key: k for k, it in enumerate(a)}
    pos_b = {it.key: k for k, it in enumerate(b)}

    # connectors first, the red ones on top
    for red in (False, True):
        for key, ka in pos_a.items():
            if key not in pos_b or (key in moved) != red:
                continue
            d.line([(xa + 10 * S, y(ka)), (xb - 10 * S, y(pos_b[key]))], fill=BAD if red else SAME,
                   width=(4 if red else 2) * S)

    def dot(x, yy, colour):
        r = 7 * S
        d.ellipse([x - r - 2 * S, yy - r - 2 * S, x + r + 2 * S, yy + r + 2 * S], fill=BG)
        d.ellipse([x - r, yy - r, x + r, yy + r], fill=colour)

    for side, items, x, colour in (("a", a, xa, A_COL),) + (() if single else (("b", b, xb, B_COL),)):
        for k, it in enumerate(items):
            yy = y(k)
            dot(x, yy, colour)
            label = f"{k + 1}  {it.name}"
            when = auto_time(it.dt)
            note = ("not in B" if side == "a" and it.key in lost else "only in B" if side == "b" and it.key in extra
                    else ("moved" if it.key in moved else ""))
            if side == "a":
                d.text((x - 22 * S - _w(d, label, f_name), yy - 17 * S), label, fill=INK, font=f_name)
                d.text((x - 22 * S - _w(d, when, f_small), yy + 3 * S), when, fill=MUTED, font=f_small)
                if note:
                    d.text((x - 22 * S - _w(d, label, f_name) - _w(d, note + "  ", f_small), yy - 14 * S), note,
                           fill=BAD, font=f_small)
            else:
                d.text((x + 22 * S, yy - 17 * S), label, fill=INK, font=f_name)
                d.text((x + 22 * S, yy + 3 * S), when, fill=MUTED, font=f_small)
                if note:
                    d.text((x + 22 * S + _w(d, label, f_name) + 12 * S, yy - 14 * S), note, fill=BAD, font=f_small)
            # Td to the next event on this side, between the rows
            if k + 1 < len(items) and it.dt is not None and items[k + 1].dt is not None:
                td = "+" + auto_time(items[k + 1].dt - it.dt)
                ym = (y(k) + y(k + 1)) // 2
                if side == "a":
                    d.text((x - 200 * S - _w(d, td, f_small), ym - 7 * S), td, fill=MUTED, font=f_small)
                    d.line([(x - 190 * S, y(k) + 12 * S), (x - 190 * S, y(k + 1) - 12 * S)], fill=LINE, width=S)
                else:
                    d.text((x + 200 * S, ym - 7 * S), td, fill=MUTED, font=f_small)
                    d.line([(x + 190 * S, y(k) + 12 * S), (x + 190 * S, y(k + 1) - 12 * S)], fill=LINE, width=S)

    # legend
    ly = h - 48 * S
    if single:
        foot = "time under each name: after the reference · +time between rows: to the next event"
        d.text((24 * S, ly - 8 * S), foot, fill=MUTED, font=f_small)
        right = max(xa + 60 * S, 24 * S + _w(d, foot, f_small) + 24 * S, 24 * S + _w(d, title, f_title) + 24 * S)
        return _png(img.crop((0, 0, int(min(w, right)), h)))
    d.line([(24 * S, ly), (64 * S, ly)], fill=SAME, width=2 * S)
    d.text((72 * S, ly - 8 * S), "same order", fill=INK, font=f_small)
    d.line([(190 * S, ly), (230 * S, ly)], fill=BAD, width=4 * S)
    d.text((238 * S, ly - 8 * S), "order changed", fill=INK, font=f_small)
    d.text((380 * S, ly - 8 * S), "time under each name: after the reference · +time between rows: to the next event",
           fill=MUTED, font=f_small)
    return _png(img)


def timing_dumbbell(rows: list[tuple[str, float | None, float | None, bool | None]],
                    unit_scale: float, unit: str, title: str) -> bytes:
    """One row per signal (name, Δt A, Δt B, matched): A and B on one time axis, joined; red = differs."""
    n = max(len(rows), 1)
    row, top, left, right = 40 * S, 104 * S, 200 * S, 210 * S
    w = 980 * S
    h = top + n * row + 70 * S
    img = Image.new("RGB", (w, h), BG)
    d = _Draw(img)
    f_title, f_head, f_name, f_small = _font(19), _font(13), _font(14), _font(12)
    d.text((24 * S, 18 * S), title, fill=INK, font=f_title)
    bad = sum(1 for r in rows if r[3] is False)
    d.text((24 * S, 48 * S), f"{bad} of {sum(1 for r in rows if r[3] is not None)} signals fire at another time "
                             f"than allowed (red)." if bad else "Every signal fires within the allowed time.",
           fill=BAD if bad else MUTED, font=f_head)
    vals = [v for r in rows for v in r[1:3] if v is not None] or [0.0]
    lo, hi = min(0.0, min(vals)), max(vals)
    if hi <= lo:
        hi = lo + unit_scale
    span = hi - lo
    x0, x1 = left, w - right
    x = lambda t: x0 + (t - lo) / span * (x1 - x0)   # noqa: E731

    # axis: hairline grid, clean ticks
    step = 10 ** math.floor(math.log10(span / unit_scale / 5)) if span > 0 else 1
    for m in (1, 2, 5, 10):
        if span / unit_scale / (step * m) <= 6:
            step *= m
            break
    t = math.ceil(lo / unit_scale / step) * step
    while t <= hi / unit_scale + 1e-12:
        xx = x(t * unit_scale)
        d.line([(xx, top - 8 * S), (xx, top + n * row)], fill=LINE, width=S)
        lab = time_text(t * unit_scale, unit_scale, unit)
        d.text((xx - _w(d, lab, f_small) / 2, top + n * row + 8 * S), lab, fill=MUTED, font=f_small)
        t += step
    la = _w(d, "A · baseline", f_head)
    d.ellipse([x0, 78 * S, x0 + 16 * S, 94 * S], outline=A_COL, width=3 * S)
    d.text((x0 + 22 * S, 76 * S), "A · baseline", fill=INK, font=f_head)
    d.ellipse([x0 + la + 44 * S, 81 * S, x0 + la + 54 * S, 91 * S], fill=B_COL)
    d.text((x0 + la + 62 * S, 76 * S), "B · new", fill=INK, font=f_head)

    for k, (name, ta, tb, ok) in enumerate(rows):
        yy = top + k * row + row // 2
        if k % 2:
            d.rectangle([x0, yy - row // 2, x1, yy + row // 2], fill="#F6F8FA")
        d.text((left - 14 * S - _w(d, name, f_name), yy - 9 * S), name, fill=INK, font=f_name)
        if ta is not None and tb is not None:
            d.line([(x(ta), yy), (x(tb), yy)], fill=BAD if ok is False else SAME, width=(4 if ok is False else 2) * S)
        if ta is not None:                                  # A: a ring, so it shows around B when they agree
            r = 9 * S
            d.ellipse([x(ta) - r, yy - r, x(ta) + r, yy + r], fill=BG, outline=A_COL, width=3 * S)
        if tb is not None:
            r = 5 * S
            d.ellipse([x(tb) - r, yy - r, x(tb) + r, yy + r], fill=B_COL)
        what = ("only in B" if ta is None else "not in B" if tb is None else
                auto_time(tb - ta, signed=True) + ("  differs" if ok is False else ""))
        d.text((x1 + 16 * S, yy - 8 * S), what, fill=BAD if ok is False or ta is None or tb is None else MUTED, font=f_small)
    d.text((x1 + 16 * S, top - 26 * S), "B − A", fill=MUTED, font=f_small)
    d.text((x0, h - 34 * S), "Δt: time after each capture's own reference", fill=MUTED, font=f_small)
    return _png(img)
