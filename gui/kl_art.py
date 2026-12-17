"""gui/kl_art.py — PAK ABU: the moving pictures on the KL billboards.

Each billboard shows one card at a time — a small hand-drawn animation on the
left (nasi lemak steaming, the flag waving, the Langkawi cable car...) and a
few words on the right — and wipes to the next one every seven seconds.

    PICS          picture painters, each draws a 100 x 100 box at time t
    CARDS         the mockup's twelve cards; DEFAULT_CARDS leaves out the two
                  "berita" samples, because the app must not show made-up news
    AdPainter     paints one billboard frame into a QImage the size the sign
                  has on screen

No photos, no network: everything is QPainter. The words side of a card does
not change, so it is painted once per card and size and reused; a frame only
redraws the picture, the songket strip and the LED rows. Qt thread only.
Scene art keeps its own fixed colours — it is a picture, like
gui/malaysia_art.py, not part of the themed chrome.
"""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                         QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient)

from gui.style import px_font

_FMT = QImage.Format.Format_ARGB32_Premultiplied
_NOPEN = QPen(Qt.PenStyle.NoPen)
TAU = math.tau

# design size of a card; the board image is painted with this scaled to fit
CW, CH = 440, 200


# ── small helpers, the canvas calls the mockup used ─────────────────────────
_CC: dict = {}


def col(s: str) -> QColor:
    """'#rrggbb' or 'rgba(r,g,b,a)' -> QColor, cached (pictures reuse a few)."""
    c = _CC.get(s)
    if c is None:
        if s.startswith("rgba"):
            r, g, b, a = (float(v) for v in s[5:-1].split(","))
            c = QColor(int(r), int(g), int(b), max(0, min(255, round(a * 255))))
        else:
            c = QColor(s)
        _CC[s] = c
    return c


def rgba(r, g, b, a=1.0) -> QColor:
    return QColor(int(r), int(g), int(b), max(0, min(255, int(a * 255))))


def _sky2(p, a, b, y0=0.0, y1=100.0):
    g = QLinearGradient(0, y0, 0, y1)
    g.setColorAt(0, col(a))
    g.setColorAt(1, col(b))
    p.fillRect(QRectF(0, y0, 100, y1 - y0), QBrush(g))


def _ell(p, x, y, rx, ry, c):
    p.setPen(_NOPEN)
    p.setBrush(c if isinstance(c, QColor) else col(c))
    p.drawEllipse(QPointF(x, y), rx, ry)


def _rect(p, x, y, w, h, c):
    p.fillRect(QRectF(x, y, w, h), c if isinstance(c, QColor) else col(c))


def _fill(p, path_or_pts, c):
    p.setPen(_NOPEN)
    p.setBrush(c if isinstance(c, QColor) else col(c))
    if isinstance(path_or_pts, QPainterPath):
        p.drawPath(path_or_pts)
    else:
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in path_or_pts]))


def _pen(c, w):
    pen = QPen(c if isinstance(c, QColor) else col(c), w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _stroke(p, path, c, w):
    p.setPen(_pen(c, w))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def _line_path(pts) -> QPainterPath:
    path = QPainterPath()
    for i, (x, y) in enumerate(pts):
        if i:
            path.lineTo(x, y)
        else:
            path.moveTo(x, y)
    return path


def _arc(p, x, y, r, a0, a1, c, w):
    """canvas arc(x, y, r, a0, a1) stroked clockwise; Qt counts degrees the
    other way round, so both angles change sign."""
    while a1 < a0:
        a1 += TAU
    p.setPen(_pen(c, w))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(x - r, y - r, 2 * r, 2 * r),
              int(-math.degrees(a0) * 16), int(-math.degrees(a1 - a0) * 16))


def _text_mid(p, s, x, y, font, c, center=False):
    """text with its middle (not its baseline) at y, like textBaseline=middle"""
    fm = QFontMetricsF(font)
    p.setFont(font)
    p.setPen(c if isinstance(c, QColor) else col(c))
    if center:
        x -= fm.horizontalAdvance(s) / 2
    p.drawText(QPointF(x, y + (fm.ascent() - fm.descent()) / 2), s)


def _star14(p, x, y, R, r, c):
    pts = []
    for i in range(28):
        a = i / 28 * TAU - math.pi / 2
        d = r if i % 2 else R
        pts.append((x + math.cos(a) * d, y + math.sin(a) * d))
    _fill(p, pts, c)


# ── the pictures (each paints a 100 x 100 box) ──────────────────────────────
_FLAG_IMG: QImage | None = None


def _flag_cloth() -> QImage:
    """The Jalur Gemilang's stripes and canton, flat; the wave is made by
    drawing it in vertical slices, each nudged up or down."""
    global _FLAG_IMG
    if _FLAG_IMG is None:
        k = 4
        img = QImage(76 * k, 46 * k, _FMT)
        img.fill(0)
        q = QPainter(img)
        q.scale(k, k)
        sh = 46 / 14
        for i in range(14):
            q.fillRect(QRectF(0, i * sh, 76, sh + .3), col("#ffffff") if i % 2 else col("#cc0001"))
        q.fillRect(QRectF(0, 0, 38, sh * 8), col("#010066"))
        q.end()
        _FLAG_IMG = img
    return _FLAG_IMG


def pic_flag(p, t):   # Jalur Gemilang waving
    _sky2(p, "#4f8fc8", "#cfe6f5")
    _rect(p, 12, 8, 2.2, 92, "#dddddd")
    _ell(p, 13, 8, 2, 2, "#e8c040")
    x0, y0, fw, fh = 14, 14, 76, 46
    sh = fh / 14
    wv = lambda s: math.sin(s * .12 - t * 4) * 3.2 * (s / fw)   # noqa: E731
    cloth, k, step = _flag_cloth(), 4, 2.5
    s = 0.0
    while s < fw:
        dy, w = wv(s), min(step + .4, fw - s)
        p.drawImage(QRectF(x0 + s, y0 + dy, w, fh), cloth, QRectF(s * k, 0, w * k, fh * k))
        p.fillRect(QRectF(x0 + s, y0 + dy, w, fh),
                   rgba(0, 0, 0, .12 * (1 + math.cos(s * .12 - t * 4)) / 2))
        s += step
    cx, cy = x0 + fw / 4, y0 + sh * 4 + wv(fw / 4)
    _ell(p, cx - 3, cy, 7, 7, "#ffcc00")
    _ell(p, cx - 1, cy, 6, 6, "#010066")
    _star14(p, cx + 7, cy, 5.5, 2.2, col("#ffcc00"))


def pic_news(p, t):   # KL by day with a live ticker
    _sky2(p, "#3d7fc0", "#bcdcf2")
    _ell(p, 80, 18, 7, 7, "rgba(255,250,220,.9)")
    for x, w, h in ((2, 12, 40), (16, 9, 52), (70, 11, 46), (84, 14, 34), (58, 8, 30)):
        _rect(p, x, 88 - h, w, h, "#8a96a6")
    for x in (33, 49):
        g = QLinearGradient(x, 0, x + 10, 0)
        g.setColorAt(0, col("#c9d3dd")); g.setColorAt(.5, col("#f4f8fb")); g.setColorAt(1, col("#8e9aa8"))
        p.setPen(_NOPEN); p.setBrush(QBrush(g))
        p.drawPolygon(QPolygonF([QPointF(a, b) for a, b in (
            (x, 88), (x, 34), (x + 2, 28), (x + 3, 20), (x + 5, 6), (x + 7, 20), (x + 8, 28),
            (x + 10, 34), (x + 10, 88))]))
    _rect(p, 43, 50, 6, 2, "#c9d3dd")
    _rect(p, 0, 86, 100, 14, "#c81e2a")
    f = font(7, QFont.Weight.Bold)
    msg = "BERITA TERKINI  •  MALAYSIA  •  TAJUK UTAMA  •  "
    _text_mid(p, msg + msg, -((t * 12) % 120), 93.5, f, col("#ffffff"))
    _rect(p, 4, 4, 18, 8, "#ffffff")
    _text_mid(p, "LIVE", 6, 8.5, f, col("#c81e2a"))


def pic_rain(p, t):   # afternoon rain over KL, with the odd flash of lightning
    m = t % 6
    flash = m < .12 or .2 < m < .28
    _sky2(p, "#c8d4e4" if flash else "#4a5a6e", "#e8eef6" if flash else "#8b9cb0")
    for x, w, h in ((2, 12, 36), (16, 9, 48), (33, 8, 62), (45, 8, 62), (62, 11, 42), (80, 16, 30)):
        _rect(p, x, 92 - h, w, h, "#2e3846")
    cl = rgba(240, 244, 250, .95) if flash else rgba(190, 200, 214, .95)
    for k in range(6):
        _ell(p, 15 + k * 15 + math.sin(t * .5 + k) * 3, 18 + (k % 2) * 6, 16, 9, cl)
    path = QPainterPath()
    for i in range(46):
        x = (i * 23.7) % 104
        y = ((i * 37.1) % 80 + t * 70) % 80 + 22
        path.moveTo(x, y); path.lineTo(x - 1.5, y + 5)
    _stroke(p, path, "rgba(220,235,255,.7)", .7)
    _rect(p, 0, 92, 100, 8, "#3a4656")


def pic_nasi_lemak(p, t):   # nasi lemak on a banana leaf, steaming
    _sky2(p, "#7a4524", "#3e2010")
    _ell(p, 50, 58, 46, 36, "#2f7a2a")
    _ell(p, 50, 58, 40, 31, "#3b8f33")
    veins = QPainterPath()
    for k in range(-3, 4):
        veins.moveTo(50, 58); veins.lineTo(50 + k * 12, 28 + abs(k) * 4)
    _stroke(p, veins, "rgba(200,240,170,.35)", .8)
    _ell(p, 42, 60, 19, 15, "#e8e2d2")
    _ell(p, 41, 57, 17, 12, "#fbf8ef")
    _ell(p, 68, 46, 11, 7.5, "#a51f14")
    for k in range(7):
        _ell(p, 61 + k * 2.4, 44 + (k % 3) * 2, 1.2, 1, "#6e1208")
    for x in (60, 72):
        _ell(p, x, 70, 7, 5.5, "#fffdf6")
        _ell(p, x, 70, 3.6, 3, "#f4b41a")
    for x, y in ((24, 74), (31, 79)):
        _ell(p, x, y, 4.5, 4, "#4c9a3a")
        _ell(p, x, y, 3.4, 3, "#e8f4d0")
    for k in range(9):
        _ell(p, 25 + (k % 3) * 3.5, 42 + (k // 3) * 3, 1.6, 1.1, "#c8924a")
    for k in range(5):
        _arc(p, 78 + (k % 2) * 3, 60 + k * 2.6, 2.2, .4, 2.6, "#d9b15a", 1)
    for k in range(3):
        u = (t * .35 + k / 3) % 1
        _stroke(p, _line_path([(34 + k * 7 + math.sin(y * .6 + t * 2 + k) * 2, 44 - u * 26 - y)
                               for y in range(14)]), rgba(255, 255, 255, .5 * (1 - u)), 1.4)


def pic_cendol(p, t):   # shaved ice, green jelly, coconut milk, gula melaka dripping
    _sky2(p, "#f4dcae", "#d89a5c")
    glass = QPainterPath(); glass.moveTo(18, 48); glass.quadTo(50, 104, 82, 48); glass.closeSubpath()
    _fill(p, glass, "rgba(255,255,255,.35)")
    bowl = QPainterPath(); bowl.moveTo(19, 50); bowl.quadTo(50, 100, 81, 50); bowl.closeSubpath()
    p.save()
    p.setClipPath(bowl, Qt.ClipOperation.IntersectClip)
    _rect(p, 0, 50, 100, 50, "#efe2c8")
    jelly = QPainterPath()
    for k in range(26):
        x, y = 24 + (k * 13.3) % 52, 56 + (k * 7.7) % 20
        jelly.moveTo(x, y); jelly.quadTo(x + 3, y + 2 + math.sin(t + k), x + 6, y)
    _stroke(p, jelly, "#3a9a48", 2)
    _rect(p, 0, 50, 100, 4, "rgba(120,60,20,.55)")
    p.restore()
    _ell(p, 50, 46, 26, 14, "#f6f8fb")
    for k in range(12):
        _ell(p, 30 + k * 3.6, 42 + math.sin(k * 2) * 3, 3, 2.4, "#ffffff")
    _stroke(p, _line_path([(x, 40 + math.sin(x * .4 + t) * 2.5) for x in range(30, 71, 2)]), "#6a3410", 2.4)
    u = (t * .6) % 1
    _ell(p, 58, 48 + u * 18, 1.4, 2, rgba(106, 52, 16, 1 - u))
    _ell(p, 50, 78, 20, 3, "rgba(80,40,10,.25)")


def pic_satay(p, t):   # satay on the grill, coals glowing, smoke rising
    _sky2(p, "#2a1208", "#120604")
    for k in range(14):
        fl = .6 + .4 * math.sin(t * 6 + k * 1.7)
        g = QRadialGradient(8 + k * 6.3, 84, 6)
        g.setColorAt(0, rgba(255, 120 + fl * 80, 40, fl)); g.setColorAt(1, rgba(255, 90, 20, 0))
        p.fillRect(QRectF(k * 6.3 + 2, 78, 12, 12), QBrush(g))
    _rect(p, 4, 70, 92, 3, "#3a3a3a")
    sticks = QPainterPath()
    for k in range(6):
        y = 30 + k * 7
        sticks.moveTo(4, y + 10); sticks.lineTo(96, y)
    _stroke(p, sticks, "#d8b47a", 1)
    meat, char = col("#8a3d14"), col("rgba(30,10,0,.5)")
    for k in range(6):
        y = 30 + k * 7
        for m in range(4):
            x = 40 + m * 9
            yy = y + 10 - (x - 4) / 92 * 10
            p.setPen(_NOPEN); p.setBrush(meat)
            p.drawRoundedRect(QRectF(x - 4, yy - 3, 8, 6), 2, 2)
            p.fillRect(QRectF(x - 3, yy, 6, 1.2), char)
    for k in range(6):
        u = (t * .25 + k / 6) % 1
        _ell(p, 30 + k * 8 + math.sin(t + k) * 4, 66 - u * 66, 5 + u * 10, 4 + u * 8,
             rgba(200, 200, 200, .18 * (1 - u)))
    for k in range(8):
        u = (t * .7 + k / 8) % 1
        _ell(p, 10 + (k * 37) % 80, 78 - u * 50, .8, .8, rgba(255, 180, 60, 1 - u))


def pic_teh_tarik(p, t):   # teh tarik pulled from mug to mug
    _sky2(p, "#7a3a12", "#2e1606")
    pull = math.sin(t * 1.4) * 6
    p.save()
    p.translate(26, 18 - pull); p.rotate(math.degrees(.7))
    _rect(p, -7, -9, 14, 18, "#dcdcdc"); _rect(p, -7, -9, 2, 18, "#b8b8b8")
    p.restore()
    stream = QPainterPath(); stream.moveTo(33, 22 - pull); stream.cubicTo(46, 30, 56, 50, 58, 68)
    pen = _pen(col("#c98a4b"), 2.6 + math.sin(t * 9) * .4); pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(stream)
    _stroke(p, stream, "rgba(255,230,190,.5)", .8)
    _rect(p, 48, 66, 20, 24, "#e6e6e6"); _rect(p, 48, 66, 20, 4, "#c98a4b")
    _ell(p, 58, 66, 10, 2.5, "#f3e2c4")
    _arc(p, 70, 78, 5, -1.3, 1.3, "#e6e6e6", 2.5)
    _ell(p, 22, 88, 18, 6, "#f4f4f4"); _ell(p, 22, 86, 14, 4.5, "#d9a24a")
    p.setPen(_pen(col("rgba(150,90,20,.7)"), .7)); p.setBrush(Qt.BrushStyle.NoBrush)
    for r in (3, 6, 9, 12):
        p.drawEllipse(QPointF(22, 86), r, r * .32)
    for k in range(3):
        u = (t * .4 + k / 3) % 1
        _stroke(p, _line_path([(54 + k * 4 + math.sin(y * .7 + t * 2) * 1.5, 62 - u * 14 - y)
                               for y in range(10)]), rgba(255, 255, 255, .4 * (1 - u)), 1)


def pic_samad(p, t):   # Bangunan Sultan Abdul Samad at sunset, clock ticking
    _sky2(p, "#f2a65a", "#6a4a7a", 0, 70)
    _rect(p, 0, 88, 100, 12, "#3f7a34")
    _rect(p, 4, 58, 92, 30, "#b5532e"); _rect(p, 42, 30, 16, 30, "#b5532e")
    arches = QPainterPath()
    for k in range(12):
        x = 7 + k * 7.5
        arches.moveTo(x, 86); arches.lineTo(x, 72)
        arches.arcTo(QRectF(x, 69.5, 5, 5), 180, -180)
        arches.lineTo(x + 5, 86); arches.closeSubpath()
    _fill(p, arches, "#f3ead8")
    _rect(p, 4, 62, 92, 1.6, "#f3ead8"); _rect(p, 4, 66, 92, 1, "#f3ead8")
    for x, y, r in ((50, 30, 8), (14, 58, 6), (86, 58, 6)):
        d = QPainterPath(); d.moveTo(x - r, y)
        d.cubicTo(x - r * 1.3, y - r, x - r * .2, y - r * 1.6, x, y - r * 2.4)
        d.cubicTo(x + r * .2, y - r * 1.6, x + r * 1.3, y - r, x + r, y)
        _fill(p, d, "#3f8f7a")
    _rect(p, 9, 54, 10, 4, "#b5532e"); _rect(p, 81, 54, 10, 4, "#b5532e")
    _ell(p, 50, 42, 5, 5, "#fffbe8")
    hands = QPainterPath()
    hands.moveTo(50, 42); hands.lineTo(50 + math.cos(t * .5) * 3.6, 42 + math.sin(t * .5) * 3.6)
    hands.moveTo(50, 42); hands.lineTo(50 + math.cos(t * .04) * 2.4, 42 + math.sin(t * .04) * 2.4)
    _stroke(p, hands, "#222222", .8)


def pic_melaka(p, t):   # the red Stadthuys and clock tower, a flower trishaw rolling by
    _sky2(p, "#5ab0e6", "#d4eefa")
    _rect(p, 0, 86, 100, 14, "#8a8a7a")
    _rect(p, 6, 44, 60, 42, "#a5281e")
    _fill(p, [(4, 44), (36, 30), (68, 44)], "#a5281e")
    for r in range(2):
        for k in range(6):
            _rect(p, 10 + k * 9.5, 52 + r * 14, 4, 8, "#f6efe2")
    _rect(p, 74, 40, 12, 46, "#b3301f")
    _fill(p, [(72, 40), (80, 28), (88, 40)], "#b3301f")
    _ell(p, 80, 48, 3.5, 3.5, "#ffffff")
    x = ((t * 9) % 140) - 20
    p.setPen(_NOPEN); p.setBrush(col("#ff5fa0")); p.drawRoundedRect(QRectF(x, 78, 14, 6), 2, 2)
    _ell(p, x + 3, 77, 3, 2.4, "#ffd23a"); _ell(p, x + 9, 76.5, 3, 2.4, "#6ad0ff")
    p.setPen(_pen(col("#222222"), 1)); p.setBrush(Qt.BrushStyle.NoBrush)
    for wx in (x + 2, x + 12):
        p.drawEllipse(QPointF(wx, 86), 2.8, 2.8)


_RAINBOW = [col(c) for c in ("#e84a4a", "#f08a2a", "#f6d02a", "#4ac06a", "#2aa8e0", "#6a5ae0", "#d24ac0")]


def pic_batu_caves(p, t):   # the hill, rainbow stairs, golden statue, pigeons
    _sky2(p, "#8ec4ea", "#eaf4fa")
    hill = QPainterPath(); hill.moveTo(0, 100); hill.lineTo(0, 40)
    hill.cubicTo(20, 10, 70, 0, 100, 30); hill.lineTo(100, 100)
    _fill(p, hill, "#b9ae9a")
    for k in range(8):
        _rect(p, 12 + k * 11, 22 + (k % 3) * 6, 2, 30, "rgba(90,80,60,.35)")
    _ell(p, 58, 36, 7, 5, "#2a2218")
    for k in range(28):
        u = k / 28
        y, half = 94 - u * 54, 17 - u * 13
        p.fillRect(QRectF(58 - half, y, half * 2, 54 / 28 + .3), _RAINBOW[k % 7])
    _fill(p, [(22, 96), (26, 46), (36, 46), (40, 96)], "#e2b430")
    _ell(p, 31, 40, 5, 6, "#e9be3c")
    _rect(p, 27.5, 30, 7, 5, "#e9be3c")
    spear = QPainterPath(); spear.moveTo(42, 30); spear.lineTo(42, 92)
    _stroke(p, spear, "#c99a20", 1.2)
    birds = QPainterPath()
    for k in range(5):
        a = t * .6 + k * 1.3
        x, y, f = 60 + math.cos(a) * (18 + k * 3), 16 + math.sin(a * 1.3) * 6, math.sin(t * 10 + k) * 1.5
        birds.moveTo(x - 2.5, y - f); birds.lineTo(x, y); birds.lineTo(x + 2.5, y - f)
    _stroke(p, birds, "#333333", .9)


def pic_langkawi(p, t):   # islands, sea, beach and the cable car
    _sky2(p, "#4fa8e0", "#c6ecfa", 0, 58)
    _ell(p, 82, 16, 6, 6, "#fff7d0")
    a = QPainterPath(); a.moveTo(0, 58); a.cubicTo(10, 22, 30, 24, 46, 58)
    _fill(p, a, "#2f7a46")
    b = QPainterPath(); b.moveTo(40, 58); b.cubicTo(56, 40, 74, 42, 86, 58)
    _fill(p, b, "#3f9256")
    _sky2(p, "#1d9ac0", "#0e5f80", 58, 84)
    waves = QPainterPath()
    for k in range(5):
        for i, x in enumerate(range(0, 101, 4)):
            y = 62 + k * 4.5 + math.sin(x * .2 + t * 1.5 + k) * .8
            waves.lineTo(x, y) if i else waves.moveTo(x, y)
    _stroke(p, waves, "rgba(255,255,255,.45)", .8)
    edge = [(x, 85 + math.sin(x * .1 + t) * 1.5) for x in range(0, 101, 4)]
    _fill(p, [(0, 100), (0, 86)] + edge + [(100, 100)], "#f1d9a0")
    _stroke(p, _line_path(edge), "rgba(255,255,255,.8)", 1)
    u = (t * .06) % 1
    gx, gy = 4 + u * 92, 30 - u * 22
    cable = QPainterPath(); cable.moveTo(4, 30); cable.lineTo(96, 8); cable.moveTo(gx, gy); cable.lineTo(gx, gy + 4)
    _stroke(p, cable, "#333333", .6)
    p.setPen(_NOPEN); p.setBrush(col("#e8433a")); p.drawRoundedRect(QRectF(gx - 3, gy + 4, 6, 5), 1.2, 1.2)
    trunk = QPainterPath(); trunk.moveTo(14, 92); trunk.quadTo(16, 80, 20, 72)
    _stroke(p, trunk, "#5a3a1a", 1.4)
    leaves = QPainterPath()
    for k in range(5):
        a = -2.8 + k * .55 + math.sin(t * 1.2) * .08
        leaves.moveTo(20, 72)
        leaves.quadTo(20 + math.cos(a) * 5, 72 + math.sin(a) * 5 - 2, 20 + math.cos(a) * 9, 72 + math.sin(a) * 9 + 3)
    _stroke(p, leaves, "#2e8a3a", 1.2)


def pic_kinabalu(p, t):   # Mount Kinabalu at dawn above the clouds
    _sky2(p, "#5a7fb8", "#f6b27a", 0, 70)
    _fill(p, [(0, 80), (18, 46), (26, 40), (32, 24), (38, 34), (44, 18), (50, 30), (56, 20), (62, 32),
              (70, 28), (82, 48), (100, 70), (100, 100), (0, 100)], "#4a5670")
    _fill(p, [(32, 24), (38, 34), (44, 18), (46, 40), (30, 42)], "rgba(255,190,140,.35)")
    f = QPainterPath(); f.moveTo(0, 100); f.lineTo(0, 78); f.cubicTo(30, 66, 70, 70, 100, 80); f.lineTo(100, 100)
    _fill(p, f, "#1f4a2a")
    cl = col("rgba(255,240,236,.75)")
    for k in range(6):
        _ell(p, ((k * 22 + t * 3) % 140) - 20, 64 + (k % 3) * 5, 14, 3.5, cl)


PICS = {
    "news": pic_news, "rain": pic_rain, "nasiLemak": pic_nasi_lemak, "cendol": pic_cendol,
    "satay": pic_satay, "tehTarik": pic_teh_tarik, "flag": pic_flag, "samad": pic_samad,
    "melaka": pic_melaka, "batuCaves": pic_batu_caves, "langkawi": pic_langkawi,
    "kinabalu": pic_kinabalu,
}

# each picture's background pair, from the mockup's cards
PIC_BG = {
    "news": ("#1a1f2c", "#2b3446"), "rain": ("#1a1f2c", "#2b3446"),
    "nasiLemak": ("#5a2a10", "#a8521c"), "cendol": ("#3c1d2a", "#7a2c4a"),
    "satay": ("#4a2a08", "#8a5a12"), "tehTarik": ("#4a1e10", "#8c3a1a"),
    "flag": ("#2a2112", "#5c4620"), "samad": ("#2a2112", "#5c4620"), "melaka": ("#2a2112", "#5c4620"),
    "batuCaves": ("#0d3b33", "#1d6b58"), "langkawi": ("#0c2f45", "#1e6688"),
    "kinabalu": ("#16331a", "#2e6232"),
}

CAT = {"berita": ("BERITA", "#d8303a"), "makanan": ("MAKANAN", "#e07a1c"),
       "sejarah": ("SEJARAH", "#b08a3a"), "pelancongan": ("PELANCONGAN", "#1f9a7a")}

# (category, picture, title, line 1, line 2)
CARDS = [
    ("berita", "news", "Berita terkini", "Tajuk utama Malaysia", "dari suapan berita Pak Abu"),
    ("makanan", "nasiLemak", "Nasi Lemak", "Santan, sambal, ikan bilis", "Sarapan kegemaran rakyat"),
    ("sejarah", "flag", "31 Ogos 1957", "\"Merdeka!\" dilaungkan 7 kali", "di Stadium Merdeka, KL"),
    ("pelancongan", "batuCaves", "Batu Caves", "272 anak tangga berwarna", "13 km dari pusat bandar KL"),
    ("makanan", "cendol", "Cendol", "Gula Melaka & santan", "Pencuci mulut hari panas"),
    ("berita", "rain", "Cuaca hari ini", "Hujan petang di Lembah Klang", "Bawa payung, Pak Abu"),
    ("sejarah", "samad", "Sultan Abdul Samad", "Siap dibina pada tahun 1897", "Menghadap Dataran Merdeka"),
    ("pelancongan", "langkawi", "Pulau Langkawi", "99 pulau di Laut Andaman", "Kereta kabel & Pantai Cenang"),
    ("makanan", "satay", "Satay Kajang", "Dibakar atas bara arang", "Kuah kacang & nasi impit"),
    ("sejarah", "melaka", "Bandar Melaka", "Tapak Warisan Dunia UNESCO", "bersama George Town, 2008"),
    ("pelancongan", "kinabalu", "Gunung Kinabalu", "4,095 m, tertinggi di Malaysia", "Taman Kinabalu, Sabah"),
    ("makanan", "tehTarik", "Roti Canai & Teh Tarik", "Kawan baik di kedai mamak", "Buka 24 jam"),
]
# the real app must not show made-up news, so the samples stay out by default
DEFAULT_CARDS = [c for c in CARDS if c[0] != "berita"]


def clean_cards(cards) -> list:
    """Keep only well-formed cards: a known category and picture, text as str."""
    out = []
    try:
        items = list(cards)
    except TypeError:
        return out
    for c in items:
        try:
            cat, pic, title, l1, l2 = c
        except (TypeError, ValueError):
            continue
        if cat not in CAT or pic not in PICS:
            continue
        out.append((cat, pic, str(title or ""), str(l1 or ""), str(l2 or "")))
    return out


def font(px: float, weight=QFont.Weight.Normal) -> QFont:
    """px_font without hinting: the scene's text is drawn through a scaled
    painter (boards, the 2% parallax), where hinted glyphs space unevenly."""
    f = px_font(px, weight)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return f


def _fit(s: str, max_w: float, size: int, weight) -> QFont:
    f = font(size, weight)
    while size > 10 and QFontMetricsF(f).horizontalAdvance(s) > max_w:
        size -= 1
        f = font(size, weight)
    return f


# ── one billboard frame ──────────────────────────────────────────────────────
_PW = round(CW * .46)                      # the picture's width on a card
_SONG = col("rgba(255,230,170,.5)")


class AdPainter:
    """Paints the rotating cards into board images. The words half of each
    card is painted once per card and board size (text is the slow part) and
    kept; a frame redraws only what moves."""

    SLOT = 7.0                              # seconds a card stays up

    def __init__(self, cards=None):
        self.set_cards(DEFAULT_CARDS if cards is None else cards)
        self._led: dict = {}

    def set_cards(self, cards) -> None:
        self.cards = clean_cards(cards)
        self._static: dict = {}

    # the part of a card that never moves
    def _static_img(self, ci: int, iw: int, ih: int) -> QImage:
        key = (ci, iw, ih)
        img = self._static.get(key)
        if img is not None:
            return img
        cat, pic, title, l1, l2 = self.cards[ci]
        name, ccol = CAT[cat]
        bg = PIC_BG.get(pic, ("#1a1f2c", "#2b3446"))
        img = QImage(iw, ih, _FMT)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.scale(iw / CW, ih / CH)
        g = QLinearGradient(0, 0, CW, CH)
        g.setColorAt(0, col(bg[0])); g.setColorAt(1, col(bg[1]))
        p.fillRect(QRectF(0, 0, CW, CH), QBrush(g))
        tx = _PW + 12
        tw = CW - tx - 10
        fb = font(14, QFont.Weight.Bold)
        bw = QFontMetricsF(fb).horizontalAdvance(name) + 14
        p.fillRect(QRectF(tx, 18, bw, 22), col(ccol))
        _text_mid(p, name, tx + 7, 29.5, fb, col("#ffffff"))
        _text_mid(p, title, tx, 78, _fit(title, tw, 32, QFont.Weight.Bold), col("#fff6e0"))
        _text_mid(p, l1, tx, 116, _fit(l1, tw, 18, QFont.Weight.Normal), col("rgba(255,240,220,.92)"))
        _text_mid(p, l2, tx, 144, _fit(l2, tw, 16, QFont.Weight.Normal), col("rgba(255,240,220,.7)"))
        p.end()
        if len(self._static) > 96:          # sizes change on resize; keep it bounded
            self._static.clear()
        self._static[key] = img
        return img

    def _led_img(self, iw: int, ih: int) -> QImage:
        img = self._led.get((iw, ih))
        if img is None:
            img = QImage(iw, ih, _FMT)
            img.fill(0)
            p = QPainter(img)
            dark = rgba(0, 0, 0, .16)
            for y in range(0, ih, 2):        # LED rows, one device pixel apart
                p.fillRect(0, y, iw, 1, dark)
            p.end()
            self._led[(iw, ih)] = img
        return img

    def _one(self, p: QPainter, ci: int, iw: int, ih: int, t: float) -> None:
        cat, pic, *_ = self.cards[ci]
        ccol = col(CAT[cat][1])
        p.drawImage(0, 0, self._static_img(ci, iw, ih))
        p.save()
        p.scale(iw / CW, ih / CH)
        # songket diamonds sliding along the foot, on the words side
        p.save()
        p.setClipRect(QRectF(_PW, 0, CW - _PW, CH), Qt.ClipOperation.IntersectClip)
        s = CH * .14
        o = (t * 18) % (s * 2)
        y = CH * .95
        path = QPainterPath()
        x = -s * 2 + o
        while x < CW + s * 2:
            path.moveTo(x, y); path.lineTo(x + s, y - s * .6); path.lineTo(x + s * 2, y)
            path.lineTo(x + s, y + s * .6); path.closeSubpath()
            x += s * 2
        p.setOpacity(.45)
        p.setPen(QPen(_SONG, 2)); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setOpacity(1)
        p.restore()
        # the moving picture on the left
        p.save()
        p.setClipRect(QRectF(0, 0, _PW, CH), Qt.ClipOperation.IntersectClip)
        p.scale(_PW / 100, CH / 100)
        try:
            PICS[pic](p, t)
        except Exception as e:              # a picture must never take the scene down
            print(f"[KLScene] picture {pic} failed: {e}")
        p.restore()
        sh = QLinearGradient(_PW - 14, 0, _PW, 0)
        sh.setColorAt(0, rgba(0, 0, 0, 0)); sh.setColorAt(1, rgba(0, 0, 0, .35))
        p.fillRect(QRectF(_PW - 14, 0, 14, CH), QBrush(sh))
        p.fillRect(QRectF(_PW, 0, 3, CH), ccol)
        if cat == "berita" and math.sin(t * 4) > 0:
            fb = font(14, QFont.Weight.Bold)
            bw = QFontMetricsF(fb).horizontalAdvance(CAT[cat][0]) + 14
            _ell(p, _PW + 12 + bw + 10, 29, 5, 5, "#ff4a4a")
        p.restore()

    def paint(self, img: QImage, i: int, t: float) -> None:
        """One frame of board i at time t, with a short wipe between cards."""
        iw, ih = img.width(), img.height()
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.cards)
        if not n:
            p.fillRect(0, 0, iw, ih, col("#0c1418"))
        else:
            v = t / self.SLOT + i * .37
            k, f = math.floor(v), v % 1
            self._one(p, (k + i) % n, iw, ih, t)
            if f > .9:
                p.save()
                p.setClipRect(QRectF(0, 0, (f - .9) / .1 * iw, ih))
                self._one(p, (k + i + 1) % n, iw, ih, t)
                p.restore()
        p.drawImage(0, 0, self._led_img(iw, ih))
        p.end()
