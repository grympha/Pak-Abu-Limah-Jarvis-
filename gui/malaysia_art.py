"""gui/malaysia_art.py — Pak Abu's Malaysian touches, painted with QPainter.

paint_songket          a faint gold songket lattice (diamonds with a small
                       star-flower in each) over the backdrop.
paint_bunga_raya_ring  a slowly turning ring of five-petal hibiscus outlines
                       around the centrepiece.

Both take a QPainter that is already active and leave its state as they found
it. Colours come from the C palette, so a re-theme repaints them too. Called
only from paint code on the Qt thread.
"""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath, QPen

from gui.theme import C

# How strongly each layer shows. The pattern is drawn at full strength into a
# layer of its own and laid down at this opacity, so crossing lines can never
# add up to more than this.
SONGKET_OPACITY = 0.07
RING_OPACITY = 0.32

_TILE = 56.0                      # one diamond of the lattice, in pixels
_layer_cache: dict = {}


def _songket_layer(w: int, h: int) -> QImage:
    key = (w, h, C.PRI)
    img = _layer_cache.get(key)
    if img is not None:
        return img
    _layer_cache.clear()          # one size at a time is all the HUD needs
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    gold = QColor(C.PRI)
    p.setPen(QPen(gold, 1.0))
    p.setBrush(Qt.BrushStyle.NoBrush)

    t, half = _TILE, _TILE / 2
    lattice = QPainterPath()
    # the diagonal lattice: lines at +45° and -45° across the whole area
    span = int((w + h) / t) + 2
    for i in range(-span, span + 1):
        x0 = i * t
        lattice.moveTo(x0, 0)
        lattice.lineTo(x0 + h, h)
        lattice.moveTo(x0, h)
        lattice.lineTo(x0 + h, 0)
    p.drawPath(lattice)

    # a small four-petal star-flower in the middle of every diamond, and a dot
    # where the lines cross: the "bunga" of the songket weave
    motif = QPainterPath()
    s = t * 0.16
    for gy in range(-1, int(h / half) + 2):
        for gx in range(-1, int(w / t) + 2):
            cx = gx * t + (half if gy % 2 else 0.0)
            cy = gy * half
            if gy % 2 == 0:
                cx += half
            motif.moveTo(cx, cy - s)
            motif.quadTo(cx + s * 0.25, cy - s * 0.25, cx + s, cy)
            motif.quadTo(cx + s * 0.25, cy + s * 0.25, cx, cy + s)
            motif.quadTo(cx - s * 0.25, cy + s * 0.25, cx - s, cy)
            motif.quadTo(cx - s * 0.25, cy - s * 0.25, cx, cy - s)
    p.drawPath(motif)
    p.end()
    _layer_cache[key] = img
    return img


def paint_songket(p: QPainter, W: float, H: float) -> None:
    """Lay the faint songket lattice over an area W×H from the origin."""
    w, h = int(W), int(H)
    if w < 2 or h < 2:
        return
    layer = _songket_layer(w, h)
    p.save()
    p.setOpacity(SONGKET_OPACITY)
    p.drawImage(0, 0, layer)
    p.restore()


def _hibiscus(cx: float, cy: float, size: float, turn: float) -> QPainterPath:
    """Five broad, round-ended petals around a centre: a bunga raya seen from
    the front."""
    def at(a: float, d: float) -> QPointF:
        return QPointF(cx + math.cos(a) * d, cy + math.sin(a) * d)

    path = QPainterPath()
    for k in range(5):
        a = turn + k * 2 * math.pi / 5
        path.moveTo(cx, cy)
        path.cubicTo(at(a - 0.62, size * 0.95), at(a - 0.42, size * 1.45), at(a, size * 1.30))
        path.cubicTo(at(a + 0.42, size * 1.45), at(a + 0.62, size * 0.95), QPointF(cx, cy))
    return path


def paint_bunga_raya_ring(p: QPainter, cx: float, cy: float, r: float, phase: float) -> None:
    """A ring of hibiscus round (cx, cy) at radius about r, turned by phase
    (seconds of animation time: one full turn takes about four minutes)."""
    if not (r > 4.0) or not math.isfinite(r):
        return
    n = 10
    ring_r = r * 1.10
    size = max(3.0, min(r * 0.085, 60.0))
    spin = (phase * 0.026) % (2 * math.pi)

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setOpacity(RING_OPACITY)
    red, gold = QColor(C.ACC), QColor(C.PRI)
    # a thin gold circle the flowers sit on
    p.setPen(QPen(gold, 1.0))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), ring_r, ring_r)
    for k in range(n):
        a = spin + k * 2 * math.pi / n
        fx, fy = cx + math.cos(a) * ring_r, cy + math.sin(a) * ring_r
        fill = QColor(red)
        fill.setAlphaF(0.35)
        p.setPen(QPen(red, max(1.0, size * 0.07)))
        p.setBrush(QBrush(fill))
        p.drawPath(_hibiscus(fx, fy, size, a))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(gold))
        p.drawEllipse(QRectF(fx - size * 0.14, fy - size * 0.14, size * 0.28, size * 0.28))
    p.restore()


def paint_wood(p: QPainter, W: float, H: float) -> None:
    """Vertical teak planks with a faint grain, in the palette's own browns."""
    w, h = int(W), int(H)
    if w < 2 or h < 2:
        return
    import random
    rnd = random.Random(1957)
    base, light, dark = QColor(C.BG), QColor(C.PANEL2), QColor(C.DARK)
    p.save()
    x = 0.0
    while x < w:
        pw = rnd.uniform(38, 74)
        c = QColor(base)
        mix = rnd.uniform(-0.5, 0.6)
        other = light if mix > 0 else dark
        k = abs(mix) * 0.45
        c.setRgbF(c.redF() * (1 - k) + other.redF() * k, c.greenF() * (1 - k) + other.greenF() * k,
                  c.blueF() * (1 - k) + other.blueF() * k)
        p.fillRect(QRectF(x, 0, pw, h), c)
        grain = QColor(dark)
        grain.setAlphaF(0.22)
        p.setPen(QPen(grain, 1.0))
        for _ in range(int(pw / 7)):
            gx = x + rnd.uniform(3, pw - 3)
            path = QPainterPath(QPointF(gx, 0))
            amp, per = rnd.uniform(1.0, 3.5), rnd.uniform(140, 320)
            y = 0.0
            while y < h:
                y += 24
                path.lineTo(gx + amp * math.sin(y / per * 2 * math.pi), y)
            p.drawPath(path)
        seam = QColor(dark)
        seam.setAlphaF(0.55)
        p.setPen(QPen(seam, 1.2))
        p.drawLine(QPointF(x, 0), QPointF(x, h))
        x += pw
    p.restore()
