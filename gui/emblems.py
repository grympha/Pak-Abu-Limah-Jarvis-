"""gui/emblems.py — Pak Abu's centre emblems and the carved arch around them.

paint_keris     a 7-luk keris, tip up: pamor blade, gold ganja, carved hulu,
                and a teal gem on the ring that glows with the voice.
paint_pendekar  a Malay warrior in a silat stance against a rising moon, keris
                in hand, a teal star above that glows with the voice.
paint_arch      the arched doorway with a carved fan (kerawang) in its top.

Each emblem is drawn in a 300-unit square scaled to radius r and takes the
voice level amp (0..1) and live (listening or speaking). Painted on the Qt
thread only. Colours come from C; the steel and the silhouette keep their own
fixed tones, as a real blade and a shadow would.
"""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QLinearGradient, QPainter, QPainterPath,
                         QPen, QRadialGradient)

from gui.theme import C

STEEL_DARK, STEEL_LIGHT = "#2d3238", "#8b959e"
WOOD_LIGHT, WOOD_DARK = "#8a4a22", "#4a230d"
SHADOW, SAMPING = "#3a0d10", "#7d1418"


def _col(hexv: str, alpha: float = 1.0) -> QColor:
    c = QColor(hexv)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def _ok(r) -> bool:
    return isinstance(r, (int, float)) and math.isfinite(r) and r > 6.0


def _amp(a) -> float:
    try:
        a = float(a)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if not math.isfinite(a) else max(0.0, min(1.0, a))


def _rings(p: QPainter, amp: float, live: bool) -> None:
    """The halo, the gold ring and the dotted voice ring, in emblem units."""
    halo = QRadialGradient(0, 0, 150)
    halo.setColorAt(0.0, _col(C.PRI, 0.30 + 0.25 * amp))
    halo.setColorAt(0.6, _col(C.PRI, 0.06 + 0.06 * amp))
    halo.setColorAt(1.0, _col(C.PRI, 0.0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(halo))
    p.drawEllipse(QPointF(0, 0), 150, 150)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_col(C.PRI, 0.35), 1.0))
    p.drawEllipse(QPointF(0, 0), 144, 144)
    pen = QPen(_col(C.GREEN, 0.55 + 0.4 * (1.0 if live else 0.0)), 2.0)
    pen.setDashPattern([1.0, 3.5])
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    rr = 132 * (1.0 + 0.045 * amp)
    p.drawEllipse(QPointF(0, 0), rr, rr)


def _gem(p: QPainter, x: float, y: float, size: float, amp: float, live: bool) -> None:
    glow = QRadialGradient(x, y, size * (3.2 + 3.0 * amp))
    glow.setColorAt(0.0, _col(C.GREEN, (0.55 if live else 0.25) + 0.35 * amp))
    glow.setColorAt(1.0, _col(C.GREEN, 0.0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(glow))
    p.drawEllipse(QPointF(x, y), size * (3.2 + 3.0 * amp), size * (3.2 + 3.0 * amp))
    p.setBrush(QBrush(_col(C.GREEN)))
    p.drawEllipse(QPointF(x, y), size, size)
    p.setBrush(QBrush(_col("#e9fff9", 0.9)))
    p.drawEllipse(QPointF(x - size * 0.25, y - size * 0.25), size * 0.35, size * 0.35)


# ── keris ────────────────────────────────────────────────────────────────────
def _blade_path() -> QPainterPath:
    top, base, luk, n = -126.0, 34.0, 7, 80
    left, right = [], []
    for i in range(n + 1):
        y = top + (base - top) * i / n
        k = (y - top) / (base - top)
        w = 2 + 13 * min(1.0, k * 1.6) - 3 * max(0.0, k - 0.85)
        sway = 7 * math.sin(k * luk * math.pi) * (0.35 + 0.65 * k)
        left.append(QPointF(sway - w, y))
        right.append(QPointF(sway + w, y))
    path = QPainterPath(left[0])
    for q in left[1:] + right[::-1]:
        path.lineTo(q)
    path.closeSubpath()
    return path


def _pamor_paths() -> list[QPainterPath]:
    out = []
    for off in (-6, -2, 3, 7):
        path = QPainterPath()
        for i in range(60):
            k = i / 59
            y = -110 + 140 * k
            kk = (y + 126) / 160
            x = (7 * math.sin(kk * 7 * math.pi) * (0.35 + 0.65 * kk)
                 + off * min(1.0, kk * 1.6) + 1.5 * math.sin(k * 23 + off))
            (path.moveTo if i == 0 else path.lineTo)(x, y)
        out.append(path)
    return out


_BLADE = None
_PAMOR = None


def paint_keris(p: QPainter, cx: float, cy: float, r: float, amp: float = 0.0, live: bool = False) -> None:
    if not _ok(r):
        return
    amp = _amp(amp)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(cx, cy)
    p.scale(r / 150.0, r / 150.0)
    _keris_back(p, amp, live)
    _keris_obj(p, amp)
    _keris_gem(p, amp, live)
    p.restore()


# PAK ABU: each emblem in three parts, in its 300-unit space - the backdrop it
# stands on, the object itself, and the gem that glows with the voice - so
# gui/emblem3d.py can give the object depth and motion on its own.
def _keris_back(p: QPainter, amp: float, live: bool) -> None:
    _rings(p, amp, live)
    # a quiet crescent behind
    moon = QPainterPath()
    moon.addEllipse(QPointF(-40, 0), 118, 118)
    cut = QPainterPath()
    cut.addEllipse(QPointF(-20, 0), 100, 100)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(_col(C.PRI, 0.22)))
    p.drawPath(moon.subtracted(cut))


def _keris_obj(p: QPainter, amp: float) -> None:
    global _BLADE, _PAMOR
    if _BLADE is None:
        _BLADE, _PAMOR = _blade_path(), _pamor_paths()
    p.save()
    p.rotate(-8)
    steel = QLinearGradient(-16, 0, 16, 0)
    steel.setColorAt(0.0, QColor(STEEL_DARK))
    steel.setColorAt(0.5, QColor(STEEL_LIGHT))
    steel.setColorAt(1.0, QColor(STEEL_DARK))
    p.setBrush(QBrush(steel))
    p.setPen(QPen(QColor("#1a1d21"), 1.2))
    p.drawPath(_BLADE)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_col("#e8eef2", 0.35 + 0.25 * amp), 0.9))
    for path in _PAMOR:
        p.drawPath(path)

    # ganja: the asymmetric guard
    ganja = QPainterPath(QPointF(-30, 34))
    ganja.lineTo(26, 34)
    ganja.quadTo(34, 36, 30, 46)
    ganja.lineTo(-22, 46)
    ganja.quadTo(-40, 44, -30, 34)
    p.setBrush(QBrush(QColor(C.PRI)))
    p.setPen(QPen(_col(C.PRI_DIM), 1.0))
    p.drawPath(ganja)
    # selut: the ring under the hilt
    p.drawRoundedRect(QRectF(-12, 46, 24, 10), 3, 3)

    # hulu: the carved hilt, bent forward like a bird's head
    hulu = QPainterPath(QPointF(-10, 56))
    hulu.cubicTo(-14, 72, -12, 88, -4, 98)
    hulu.cubicTo(2, 108, 4, 116, -2, 124)
    hulu.cubicTo(12, 126, 26, 118, 28, 106)
    hulu.cubicTo(30, 96, 20, 92, 16, 84)
    hulu.cubicTo(12, 74, 12, 64, 10, 56)
    hulu.closeSubpath()
    wood = QLinearGradient(-14, 56, 28, 124)
    wood.setColorAt(0.0, QColor(WOOD_LIGHT))
    wood.setColorAt(1.0, QColor(WOOD_DARK))
    p.setBrush(QBrush(wood))
    p.setPen(QPen(QColor(C.PRI), 1.6))
    p.drawPath(hulu)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(_col(C.PRI, 0.8), 1.0))
    for y in (70, 82):
        carve = QPainterPath(QPointF(-6, y))
        carve.quadTo(2, y + 4, 10, y)
        p.drawPath(carve)
    p.restore()


def _keris_gem(p: QPainter, amp: float, live: bool) -> None:
    p.save()
    p.rotate(-8)
    _gem(p, 0, 51, 4.2, amp, live)
    p.restore()


# ── pendekar ─────────────────────────────────────────────────────────────────
def paint_pendekar(p: QPainter, cx: float, cy: float, r: float, amp: float = 0.0, live: bool = False) -> None:
    if not _ok(r):
        return
    amp = _amp(amp)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(cx, cy)
    p.scale(r / 150.0, r / 150.0)
    _pendekar_back(p, amp, live)
    _pendekar_obj(p, amp)
    _pendekar_gem(p, amp, live)
    p.restore()


def _pendekar_back(p: QPainter, amp: float, live: bool) -> None:
    _rings(p, amp, live)
    moon = QRadialGradient(0, 0, 112)
    moon.setColorAt(0.0, _col(C.ACC2))
    moon.setColorAt(1.0, _col(C.PRI))
    p.setPen(QPen(QColor(C.PRI), 2.0))
    p.setBrush(QBrush(moon))
    p.drawEllipse(QPointF(0, 0), 112, 112)


def _pendekar_obj(p: QPainter, amp: float) -> None:
    p.save()
    shadow = QColor(SHADOW)

    def limb(points, width):
        pen = QPen(shadow, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath(QPointF(*points[0]))
        for q in points[1:]:
            path.lineTo(QPointF(*q))
        p.drawPath(path)

    limb([(12, 2), (42, 36), (48, 84)], 15)          # front leg, knee bent
    limb([(48, 84), (64, 84)], 8)
    limb([(-10, 2), (-42, 44), (-70, 84)], 15)       # rear leg, stretched
    limb([(-70, 84), (-84, 84)], 8)
    limb([(14, -44), (40, -50), (60, -68)], 11)      # guard arm
    limb([(-12, -44), (-34, -28), (-52, -16)], 11)   # arm holding the keris

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(shadow))
    torso = QPainterPath(QPointF(-15, -54))
    torso.quadTo(1, -58, 17, -54)
    torso.lineTo(15, 2)
    torso.lineTo(-13, 2)
    torso.closeSubpath()
    p.drawPath(torso)
    p.drawEllipse(QPointF(1, -66), 11.5, 11.5)
    tanjak = QPainterPath(QPointF(-13, -78))
    for q in ((15, -78), (12, -70), (-11, -70)):
        tanjak.lineTo(*q)
    tanjak.closeSubpath()
    peak = QPainterPath(QPointF(5, -78))
    peak.lineTo(24, -98)
    peak.lineTo(15, -76)
    peak.closeSubpath()
    palm = QPainterPath(QPointF(58, -70))
    for q in ((70, -78), (70, -66), (62, -62)):
        palm.lineTo(*q)
    palm.closeSubpath()
    for path in (tanjak, peak, palm):
        p.drawPath(path)

    samping = QPainterPath(QPointF(-20, -12))
    for q in ((22, -12), (30, 16), (-28, 16)):
        samping.lineTo(*q)
    samping.closeSubpath()
    p.setBrush(QBrush(QColor(SAMPING)))
    p.setPen(QPen(QColor(C.PRI), 1.2))
    p.drawPath(samping)
    p.drawLine(QPointF(-22, 2), QPointF(26, 2))

    # the keris in the rear hand, point down and back
    p.save()
    p.translate(-52, -16)
    p.rotate(36)
    blade = QPainterPath(QPointF(-3, 0))
    for (c1, e) in (((-7, 8), (-3, 14)), ((1, 21), (-3, 28)), ((-7, 35), (-3, 42))):
        blade.quadTo(QPointF(*c1), QPointF(*e))
    blade.lineTo(-2, 54)
    blade.lineTo(0, 42)
    for (c1, e) in (((4, 35), (0, 28)), ((-4, 21), (0, 14)), ((4, 7), (-3, 0))):
        blade.quadTo(QPointF(*c1), QPointF(*e))
    blade.closeSubpath()
    p.setBrush(QBrush(_col("#d4dbe1", 0.85 + 0.15 * amp)))
    p.setPen(QPen(QColor("#1a1d21"), 0.7))
    p.drawPath(blade)
    p.setPen(QPen(QColor(C.PRI), 3))
    p.drawLine(QPointF(-8, -1), QPointF(6, -1))
    p.restore()

    p.setPen(QPen(_col(C.PRI, 0.7), 1.5))
    p.drawLine(QPointF(-90, 86), QPointF(90, 86))
    p.restore()


def _pendekar_gem(p: QPainter, amp: float, live: bool) -> None:
    _gem(p, 0, -124, 5.0, amp, live)


FLAT = {"keris": paint_keris, "pendekar": paint_pendekar}
PARTS = {
    "keris":    {"back": _keris_back, "obj": _keris_obj, "gem": _keris_gem},
    "pendekar": {"back": _pendekar_back, "obj": _pendekar_obj, "gem": _pendekar_gem},
}
# The centre of the window uses the 3D, animated versions (gui/emblem3d.py).
from gui.emblem3d import keris_3d, pendekar_3d  # noqa: E402
EMBLEMS = {"keris": keris_3d, "pendekar": pendekar_3d}


# ── the arch ─────────────────────────────────────────────────────────────────
def paint_arch(p: QPainter, rect: QRectF) -> None:
    """An arched doorway filling rect, with a carved fan in its top."""
    w, h = rect.width(), rect.height()
    if not (w > 20 and h > 20):
        return
    x0, x1, top, bottom = rect.left(), rect.right(), rect.top(), rect.bottom()
    cx = rect.center().x()
    spring = top + h * 0.40

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for inset, col, width in ((0, _col(C.PRI, 0.95), 2.0), (14, _col(C.PRI, 0.35), 1.0)):
        path = QPainterPath(QPointF(x0 + inset, bottom))
        path.lineTo(x0 + inset, spring + inset * 0.3)
        path.quadTo(QPointF(cx, top - h * 0.04 + inset * 1.2), QPointF(x1 - inset, spring + inset * 0.3))
        path.lineTo(x1 - inset, bottom)
        p.setPen(QPen(col, width))
        p.drawPath(path)

    # the carved fan: two arcs, seven spokes, five leaf motifs
    fy = top + h * 0.30
    R = min(w * 0.22, h * 0.26)
    p.setPen(QPen(_col(C.PRI, 0.35), 1.2))
    for rr in (R, R * 0.77):
        p.drawArc(QRectF(cx - rr, fy - rr, 2 * rr, 2 * rr), 0, 180 * 16)
    for k in range(7):
        a = math.radians(160 - k * (140 / 6))
        p.drawLine(QPointF(cx, fy), QPointF(cx + math.cos(a) * R * 0.94, fy - math.sin(a) * R * 0.94))
    p.setPen(QPen(_col(C.PRI, 0.75), 1.4))
    leaf = R * 0.09
    for k in range(5):
        a = math.radians(165 - k * (150 / 4))
        lx, ly = cx + math.cos(a) * R * 0.86, fy - math.sin(a) * R * 0.86
        path = QPainterPath(QPointF(lx - leaf, ly))
        path.quadTo(QPointF(lx, ly - leaf * 1.1), QPointF(lx + leaf, ly))
        path.quadTo(QPointF(lx, ly + leaf * 1.1), QPointF(lx - leaf, ly))
        p.drawPath(path)
    p.restore()
