"""gui/kl_city.py — PAK ABU: the Kuala Lumpur skyline, its camera and its
cached picture.

The city is a list of flat faces (prisms cut into side quads and a roof),
built once on first use: KLCC, Merdeka 118, Menara KL, Exchange 106, Menara
Telekom, Four Seasons and a few hundred ordinary towers, shophouses and tree
clumps. 1 unit = 125 m, laid out the way the skyline reads from the
south-west.

render_backdrop() paints sky, ground, city and the road surfaces into one
QPixmap. It is slow (a few hundred ms in Python), so the scene calls it only
when the size or day/night changes; every frame just blits it. The picture is
painted 2% larger than the widget, because the scene shifts it with the
mouse (parallax) and must never show an edge.

Qt thread only (QPainter on QImage). Fixed colours: this is a picture, not
themed chrome.
"""
from __future__ import annotations

import math

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                         QPainter, QPen, QPixmap, QPolygonF, QRadialGradient)

from gui.kl_art import font

_FMT = QImage.Format.Format_ARGB32_Premultiplied
_NOPEN = QPen(Qt.PenStyle.NoPen)
TAU = math.tau

# ── camera (fixed: the scene does not drag or zoom) ─────────────────────────
YAW, PITCH, DIST = 0.0, -.17, 9.5
M, G = 1 / 125, -1.55               # metres -> units; ground height
PARALLAX_SCALE = 1.02               # the city layer is drawn this much larger

JADE, EMAS, PUTIH = (79, 227, 208), (240, 184, 74), (230, 245, 242)


def rnd(s: float) -> float:
    """The mockup's hash: a repeatable 'random' number in [0, 1) per seed."""
    x = math.sin(s * 127.1 + 311.7) * 43758.5453
    return x - math.floor(x)


def mix(a, b, f):
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f)


def rgba(c, a: float = 1.0) -> QColor:
    return QColor(int(c[0]), int(c[1]), int(c[2]), max(0, min(255, int(a * 255))))


class Cam:
    """The mockup's setCam()/P(): yaw, pitch, a distance and a focal length
    that follows the smaller side of the widget."""

    def __init__(self, W: float, H: float):
        self.W, self.H = W, H
        self.cy, self.sy = math.cos(YAW), math.sin(YAW)
        self.cp, self.sp = math.cos(PITCH), math.sin(PITCH)
        self.f = min(W, H) * 1.55
        self.cx, self.cyy = W * .4, H * .62

    def P(self, x, y, z):
        X = x * self.cy - z * self.sy
        Z = x * self.sy + z * self.cy
        Y = y * self.cp - Z * self.sp
        Z = y * self.sp + Z * self.cp + DIST
        s = self.f / max(.2, Z)
        return (self.cx + X * s, self.cyy - Y * s, Z, s)

    def Pa(self, pts: np.ndarray):
        """P() for an (N, 3) array at once."""
        x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
        X = x * self.cy - z * self.sy
        Z = x * self.sy + z * self.cy
        Y = y * self.cp - Z * self.sp
        Z = y * self.sp + Z * self.cp + DIST
        s = self.f / np.maximum(.2, Z)
        return self.cx + X * s, self.cyy - Y * s, Z, s

    def horizon(self) -> float:
        return self.P(0, G, 60)[1]


# ── the model ───────────────────────────────────────────────────────────────
MAT = {
    "steel":    {"lit": (236, 214, 178), "shade": (86, 92, 104), "line": .22, "mull": 14, "glass": True},
    "glassB":   {"lit": (150, 182, 200), "shade": (40, 58, 74), "line": .18, "mull": 10, "glass": True},
    "glassD":   {"lit": (92, 104, 112), "shade": (26, 32, 40), "line": .14, "mull": 8, "glass": True},
    "glassG":   {"lit": (234, 186, 102), "shade": (92, 74, 52), "line": .2, "mull": 10, "glass": True},
    "concrete": {"lit": (226, 208, 182), "shade": (96, 96, 100), "line": .28, "mull": 6, "glass": False},
    "condo":    {"lit": (214, 200, 186), "shade": (82, 86, 92), "line": .32, "mull": 5, "glass": False},
    "podium":   {"lit": (196, 172, 140), "shade": (70, 66, 64), "line": .18, "mull": 0, "glass": False},
}
_HILL = {"lit": (70, 96, 64), "shade": (30, 44, 34), "line": 0, "mull": 0, "glass": False}
_TREE = {"lit": (96, 128, 70), "shade": (32, 52, 36), "line": 0, "mull": 0, "glass": False}
_v = (-.82, .35, -.45)
SUN = tuple(c / math.sqrt(sum(q * q for q in _v)) for c in _v)


class Face:
    __slots__ = ("side", "i0", "n", "c", "lit", "mat", "floors", "seed", "nrm", "mid", "top", "mast")

    def __init__(self, **kw):
        self.side = False; self.lit = 0.0; self.floors = 0; self.top = None
        self.mast = False; self.nrm = self.mid = None; self.mat = None
        for k, v in kw.items():
            setattr(self, k, v)


class Model:
    def __init__(self):
        self.faces: list[Face] = []
        self.pts: list = []
        self.labels: list = []

    def add(self, pts) -> int:
        i0 = len(self.pts)
        self.pts.extend(pts)
        return i0

    def prism(self, cx, cz, y1, y2, low, high, mat, floors=0, cap=True):
        high = high or low
        n = len(low)
        A = [(cx + x, y1, cz + z) for x, z in low]
        B = [(cx + x, y2, cz + z) for x, z in high]
        for i in range(n):
            j = (i + 1) % n
            nx, nz = A[j][2] - A[i][2], -(A[j][0] - A[i][0])
            ln = math.hypot(nx, nz) or 1
            nx, nz = nx / ln, nz / ln
            mx, mz = (A[i][0] + A[j][0]) / 2 - cx, (A[i][2] + A[j][2]) / 2 - cz
            if nx * mx + nz * mz < 0:
                nx, nz = -nx, -nz
            lit = max(0.0, nx * SUN[0] + nz * SUN[2])
            self.faces.append(Face(
                side=True, i0=self.add([A[i], A[j], B[j], B[i]]), n=4,
                c=mix(mat["shade"], mat["lit"], lit ** .8), lit=lit, mat=mat, floors=floors,
                seed=len(self.faces), nrm=(nx, nz),
                mid=((A[i][0] + A[j][0]) / 2, (A[i][2] + A[j][2]) / 2)))
        if cap:
            self.faces.append(Face(i0=self.add(B), n=n, c=mix(mat["shade"], mat["lit"], .55),
                                   mat=mat, seed=len(self.faces), top=y2))

    def mast(self, x, z, y1, y2, c=(230, 225, 215)):
        self.faces.append(Face(mast=True, i0=self.add([(x, y1, z), (x, y2, z)]), n=2, c=c,
                               seed=len(self.faces)))


def circle(r, n=16, sx=1.0, sz=1.0):
    return [(math.cos(i / n * TAU) * r * sx, math.sin(i / n * TAU) * r * sz) for i in range(n)]


def rect(w, d, rot=0.0):
    c, s = math.cos(rot), math.sin(rot)
    return [(x * c - z * s, x * s + z * c) for x, z in ((-w, -d), (w, -d), (w, d), (-w, d))]


def chamfer(r, c):
    return [(r, -(r - c)), (r, r - c), (r - c, r), (-(r - c), r), (-r, r - c), (-r, -(r - c)),
            (-(r - c), -r), (r - c, -r)]


def scale(o, k):
    return [(x * k, z * k) for x, z in o]


def star(r):
    """the Petronas plan: an eight-pointed star with rounded lobes"""
    o = []
    for i in range(32):
        a = i / 32 * TAU + math.pi / 8
        k = i % 4
        f = 1 if k == 0 else .86 if k == 2 else .79
        o.append((math.cos(a) * r * f, math.sin(a) * r * f))
    return o


def _rot(o, a):
    c, s = math.cos(a), math.sin(a)
    return [(x * c - z * s, x * s + z * c) for x, z in o]


def _petronas(m, cx, cz):
    Ht = 452 * M
    roof, r = Ht * .83, .25
    for a, b, k in ((0, .6, 1), (.6, .68, .9), (.68, .74, .8), (.74, .79, .68), (.79, .83, .56)):
        m.prism(cx, cz, G + a * Ht, G + b * Ht, star(r * k), star(r * k * .98), MAT["steel"],
                round((b - a) * 88))
    for k in range(4):
        m.prism(cx, cz, G + roof + k * .045, G + roof + (k + 1) * .045,
                circle(r * (.46 - k * .08), 16), circle(r * (.42 - k * .08), 16), MAT["steel"])
    m.mast(cx, cz, G + roof + .18, G + Ht, (245, 235, 210))


def _klcc(m, cx, cz):
    _petronas(m, cx - .33, cz)
    _petronas(m, cx + .33, cz)
    bh = G + 452 * M * .39
    m.prism(cx, cz, bh, bh + .06, rect(.14, .035), None, MAT["glassD"])      # the skybridge
    m.prism(cx, cz + .25, G, G + .16, rect(.75, .3), None, MAT["podium"])
    m.labels.append(("KLCC", cx, G + 452 * M + .15, cz))


def _merdeka(m, cx, cz):
    Ht = 679 * M
    body = Ht * .7
    L = [(0, .24), (.22, .235), (.4, .215), (.53, .185), (.62, .15), (.68, .11), (.7, .06)]
    for i in range(len(L) - 1):
        r1 = i * .26
        m.prism(cx, cz, G + L[i][0] * Ht, G + L[i + 1][0] * Ht, _rot(circle(L[i][1], 10), r1),
                _rot(circle(L[i + 1][1], 10), r1 + .26), MAT["glassB"], round((L[i + 1][0] - L[i][0]) * 118))
    m.mast(cx, cz, G + body, G + Ht, (220, 230, 238))
    m.labels.append(("Merdeka 118", cx, G + Ht + .15, cz))


def _kl_tower(m, cx, cz):
    g, Ht = G + .22, 421 * M                    # Bukit Nanas lifts it
    m.prism(cx, cz, G, g, circle(.7, 14, 1, .7), circle(.25, 14, 1, .7), _HILL, 0)
    m.prism(cx, cz, g, g + Ht * .62, circle(.05, 10), circle(.043, 10), MAT["concrete"], 0)
    pr = [(.62, .043), (.645, .085), (.67, .125), (.7, .14), (.73, .135), (.755, .11), (.775, .07), (.79, .04)]
    for i in range(len(pr) - 1):
        m.prism(cx, cz, g + pr[i][0] * Ht, g + pr[i + 1][0] * Ht, circle(pr[i][1], 16),
                circle(pr[i + 1][1], 16), MAT["glassD"] if i == 3 else MAT["concrete"])
    m.mast(cx, cz, g + .79 * Ht, g + Ht)
    m.labels.append(("Menara KL", cx, g + Ht + .15, cz))


def _exchange(m, cx, cz):
    Ht = 445 * M
    m.prism(cx, cz, G, G + Ht * .88, chamfer(.22, .07), chamfer(.2, .07), MAT["glassB"], 96)
    m.prism(cx, cz, G + Ht * .88, G + Ht, chamfer(.2, .07), chamfer(.09, .03), MAT["glassB"])
    m.labels.append(("Exchange 106", cx, G + Ht + .15, cz))


def _telekom(m, cx, cz):
    Ht = 310 * M
    for i in range(6):
        f1, f2 = i / 6, (i + 1) / 6
        o1 = [(x + .08 * f1 * f1, z) for x, z in circle(.2 * (1 - f1 * .5), 14, 1, .8)]
        o2 = [(x + .08 * f2 * f2, z) for x, z in circle(.2 * (1 - f2 * .5), 14, 1, .8)]
        m.prism(cx, cz, G + f1 * Ht, G + f2 * Ht, o1, o2, MAT["glassB"], 9)
    m.prism(cx - .24, cz, G, G + Ht * .38, circle(.08, 10, .6, 1), circle(.02, 10, .6, 1), MAT["glassB"], 0)


def _four_seasons(m, cx, cz):
    Ht = 343 * M
    m.prism(cx, cz, G, G + Ht * .86, rect(.12, .18, .3), None, MAT["glassD"], 65)
    m.prism(cx, cz, G + Ht * .86, G + Ht, rect(.12, .18, .3), rect(.03, .18, .3), MAT["glassD"])


def _office(m, cx, cz, h, w, d, rot, kind, mat, seed):
    """an ordinary tower with one of several tops, like the slabs and condos"""
    o = circle(w, 12, 1, d / w) if kind == 1 else scale(chamfer(1, .3), w) if kind == 2 else rect(w, d, rot)
    m.prism(cx, cz, G, G + h, o, None, mat, round(h * 125 / 4))
    top = rnd(seed)
    if top > .75:                                                    # stepped crown
        m.prism(cx, cz, G + h, G + h + .08, scale(o, .7), scale(o, .55), mat)
    elif top > .55:                                                  # plant room, mast
        m.prism(cx, cz, G + h, G + h + .05, scale(o, .5), None, MAT["concrete"])
        if rnd(seed + 1) > .5:
            m.mast(cx, cz, G + h + .05, G + h + .35)
    elif top > .45:                                                  # pointed top
        m.prism(cx, cz, G + h, G + h + .12, o, scale(o, .1), mat)


_MODEL: Model | None = None


def model() -> Model:
    global _MODEL
    if _MODEL is not None:
        return _MODEL
    m = Model()
    named = [(1.5, 8.5), (4.6, 7.2), (6.4, 10), (-3.4, 7.6), (-6.2, 10.5), (-1.9, 6.6)]
    _klcc(m, 1.5, 8.5); _merdeka(m, 4.6, 7.2); _kl_tower(m, 6.4, 10)
    _exchange(m, -3.4, 7.6); _telekom(m, -6.2, 10.5); _four_seasons(m, -1.9, 6.6)
    mats = [MAT["glassB"], MAT["glassD"], MAT["concrete"], MAT["condo"], MAT["condo"], MAT["glassG"], MAT["concrete"]]
    for i in range(260):
        x, z = (rnd(i) - .5) * 22, 4 + rnd(i + 99) * 13
        if math.hypot(x, z) < 4.2:
            continue
        if any(math.hypot(x - nx, z - nz) < .85 for nx, nz in named):
            continue
        band = .55 if z < 6.5 else 1                 # nearer rows stay lower so the skyline shows
        tall = rnd(i + 3) > .78
        h = (1.6 + rnd(i + 5) * 1.6 if tall else .3 + rnd(i + 5) * 1.3) * band
        _office(m, x, z, h, .14 + rnd(i + 7) * .16, .12 + rnd(i + 9) * .14, rnd(i + 11) * .6 - .3,
                math.floor(rnd(i + 13) * 3.4) % 3, mats[math.floor(rnd(i + 17) * len(mats))], i)
    # low-rise shophouses and houses in front
    for i in range(220):
        x, z = (rnd(i + 500) - .5) * 18, 3.2 + rnd(i + 700) * 4
        if math.hypot(x, z) < 3.4:
            continue
        m.prism(x, z, G, G + .05 + rnd(i + 900) * .14,
                rect(.06 + rnd(i + 1) * .08, .05 + rnd(i + 2) * .06, rnd(i + 3)), None,
                MAT["podium"] if rnd(i + 4) > .5 else MAT["condo"], 0)
    # KL is greener than you'd think: tree clumps as low dark-green blobs
    for i in range(90):
        x, z = (rnd(i + 1500) - .5) * 18, 3 + rnd(i + 1700) * 5
        if math.hypot(x, z) < 3.3:
            continue
        m.prism(x, z, G, G + .05, circle(.12 + rnd(i) * .1, 7), circle(.07, 7), _TREE)
    m.pts = np.array(m.pts, dtype=float)
    _MODEL = m
    return m


# ── streets: three roads in front of the city, nearest first ────────────────
ROADS = [
    {"z": .9, "y": 0, "w": .36, "lanes": (-.12, -.05, .05, .12), "cars": 70, "v": .9},
    {"z": 1.9, "y": 0, "w": .26, "lanes": (-.06, .06), "cars": 44, "v": .7},
    {"z": 2.6, "y": .16, "w": .2, "lanes": (-.045, .045), "cars": 38, "v": 1.1, "elevated": True},
]
RAIL = {"z": 3.1, "y": .3}
HIGHWAY = {"z": 3.05, "x1": -12, "x2": 12}
# [x, z, width, height, pole height, kind]
BOARDS = [
    (-4.6, 1.4, 1.2, .6, .3, "road"), (-1.3, 2.25, 1.1, .55, .45, "road"),
    (2.0, 1.4, 1.2, .6, .3, "road"), (5.0, 2.25, 1.1, .55, .45, "road"),
    (-6.4, 4.3, 1.4, .7, .6, "rooftop"), (4.4, 4.4, 1.6, .8, .55, "rooftop"),
]


def frange(a, b, step):
    x = a
    while x <= b + 1e-9:
        yield x
        x += step


# ── painting the backdrop ───────────────────────────────────────────────────
def _box_blur(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    """running mean over 2r+1 samples along one axis (edges repeat)"""
    if r < 1:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float32)
    n = a.shape[axis]
    if axis == 0:
        return (c[2 * r + 1:2 * r + 1 + n] - c[:n]) / (2 * r + 1)
    return (c[:, 2 * r + 1:2 * r + 1 + n] - c[:, :n]) / (2 * r + 1)


def blur(img: QImage, sigma: float) -> QImage:
    """Gaussian-ish blur (three box passes) of a premultiplied image, with
    numpy. Canvas has ctx.filter = blur(); QPainter has nothing like it."""
    w, h = img.width(), img.height()
    r = max(1, int(round(sigma)))
    img = img.convertToFormat(_FMT)
    ptr = img.constBits()
    ptr.setsize(img.sizeInBytes())
    a = np.frombuffer(ptr, np.uint8).reshape(h, img.bytesPerLine())[:, :w * 4]
    a = a.reshape(h, w, 4).astype(np.float32)
    for _ in range(3):
        a = _box_blur(a, r, 1)
        a = _box_blur(a, r, 0)
    out = np.ascontiguousarray(np.clip(a + .5, 0, 255).astype(np.uint8))
    return QImage(out.data, w, h, w * 4, _FMT).copy()


def _soft(W, H, sigma, draw, k=.5) -> QImage:
    """Paint at a fraction of the size and blur: the cheap way to get the
    mockup's blurred clouds and sun rays. The caller scales it back up."""
    img = QImage(max(1, int(W * k)), max(1, int(H * k)), _FMT)
    img.fill(0)
    q = QPainter(img)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    q.scale(k, k)
    draw(q)
    q.end()
    return blur(img, sigma * k)


def _crescent(r: float, dpr: float) -> QImage:
    """a waxing crescent, cut on its own small image so it sits cleanly on the sky"""
    s = math.ceil(r * 2 + 4)
    img = QImage(int(s * dpr), int(s * dpr), _FMT)
    img.setDevicePixelRatio(dpr)
    img.fill(0)
    q = QPainter(img)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QRadialGradient(QPointF(s / 2, s / 2), r, QPointF(s / 2 - r * .3, s / 2 - r * .2))
    g.setColorAt(0, QColor("#fffbe8")); g.setColorAt(1, QColor("#f2dfa6"))
    q.setPen(_NOPEN); q.setBrush(QBrush(g))
    q.drawEllipse(QPointF(s / 2, s / 2), r, r)
    q.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationOut)
    q.setBrush(QColor(0, 0, 0))
    q.drawEllipse(QPointF(s / 2 + r * .42, s / 2 - r * .18), r * .92, r * .92)
    q.end()
    return img


def _grad(x0, y0, x1, y1, stops) -> QBrush:
    g = QLinearGradient(x0, y0, x1, y1)
    for pos, c in stops:
        g.setColorAt(max(0.0, min(1.0, pos)), c)
    return QBrush(g)


def _sky(p: QPainter, cam: Cam, day: bool, dpr: float):
    W, H = cam.W, cam.H
    hz = cam.horizon()
    f = max(.2, min(.95, hz / H))
    stars = []
    if day:
        p.fillRect(QRectF(0, 0, W, H), _grad(0, 0, 0, H, [
            (0, QColor("#3f6187")), (f * .42, QColor("#7f9bb3")), (f * .7, QColor("#cdbfae")),
            (f * .88, QColor("#f0c08a")), (f, QColor("#f7b56c")), (min(1, f + .03), QColor("#a8714a")),
            (1, QColor("#241c18"))]))
        sx, sy = W * .07, hz - H * .2

        def rays(q):  # god rays fanning up from the low sun
            for k in range(7):
                a = -math.pi * (-.02 + k * .05) + rnd(k) * .05
                w, L = .006 + rnd(k + 9) * .01, W * .9
                q.setPen(_NOPEN)
                q.setBrush(_grad(sx, sy, sx + math.cos(a) * L, sy + math.sin(a) * L,
                                 [(0, QColor(255, 220, 160, 18)), (1, QColor(255, 214, 150, 0))]))
                q.drawPolygon(QPolygonF([QPointF(sx, sy),
                                         QPointF(sx + math.cos(a - w) * L, sy + math.sin(a - w) * L),
                                         QPointF(sx + math.cos(a + w) * L, sy + math.sin(a + w) * L)]))
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        p.drawImage(QRectF(0, 0, W, H), _soft(W, H, 6, rays, k=.25))
        sun = QRadialGradient(sx, sy, W * .6)
        sun.setColorAt(0, QColor(255, 238, 200, 242)); sun.setColorAt(.04, QColor(255, 214, 150, 191))
        sun.setColorAt(.25, QColor(255, 180, 110, 77)); sun.setColorAt(1, QColor(255, 170, 100, 0))
        p.fillRect(QRectF(0, 0, W, H), QBrush(sun))
        p.setPen(_NOPEN); p.setBrush(QColor(255, 250, 235))
        p.drawEllipse(QPointF(sx, sy), 13, 13)
        p.restore()

        def clouds(q):  # cool grey on top, lit peach and rose underneath by the low sun
            for x, y, w, h in ((.06, .2, .2, .05), (.24, .13, .12, .035), (.52, .1, .22, .045),
                               (.78, .18, .14, .035), (.15, .33, .1, .02), (.4, .27, .14, .025),
                               (.66, .31, .12, .02)):
                yy = H * y * f / .62
                for k in range(6):
                    cx = W * (x + (k - 2.5) * w * .22)
                    cy = yy + math.sin(k * 1.9) * H * h * .25
                    r = W * w * (.4 - abs(k - 2.5) * .05)
                    ry = r * h / w * 1.3
                    q.setPen(_NOPEN)
                    q.setBrush(_grad(0, cy - ry, 0, cy + ry, [
                        (0, QColor(214, 214, 226, 82)), (.55, QColor(246, 206, 182, 77)),
                        (1, QColor(255, 160, 110, 77))]))
                    q.drawEllipse(QPointF(cx, cy), r, ry)
        p.drawImage(QRectF(0, 0, W, H), _soft(W, H, 9, clouds, k=.25))

        def streaks(q):  # long thin streaks of cloud along the horizon, glowing orange
            for k in range(4):
                y = hz - H * (.06 + k * .035)
                q.setPen(_NOPEN)
                q.setBrush(rgba((255, 160 + k * 15, 110 + k * 10), .22 - k * .04))
                q.drawEllipse(QPointF(W * (.25 + k * .18), y), W * (.22 - k * .03), 3 + k)
        p.drawImage(QRectF(0, 0, W, H), _soft(W, H, 2, streaks))
    else:
        p.fillRect(QRectF(0, 0, W, H), _grad(0, 0, 0, H, [
            (0, QColor("#010510")), (f * .6, QColor("#04122a")), (f * .92, QColor("#0b2a3c")),
            (f, QColor("#123c48")), (min(1, f + .03), QColor("#061a20")), (1, QColor("#020a0d"))]))
        # the city's own glow rising off the horizon
        cg = QRadialGradient(W * .45, hz, W * .55)
        cg.setColorAt(0, rgba(JADE, .16)); cg.setColorAt(1, rgba(JADE, 0))
        p.fillRect(QRectF(0, 0, W, H), QBrush(cg))
        for i in range(320):
            x, y = rnd(i + 4000) * W, rnd(i + 4100) ** 1.4 * (hz - 10)
            b = rnd(i + 4200)
            fade = 1 - y / hz
            r = 1.6 if b > .96 else 1.1 if b > .8 else .7
            p.fillRect(QRectF(x - r / 2, y - r / 2, r, r), rgba((230, 240, 255), (.25 + b * .7) * fade))
            if b > .9:
                stars.append((x, y, rnd(i + 4300) * TAU, (.5 + b * .5) * fade))
        # a thin band of the Milky Way
        p.save()
        p.translate(W * .55, hz * .45)
        p.rotate(math.degrees(-.35))
        p.fillRect(QRectF(-W * .7, -H * .08, W * 1.4, H * .16), _grad(0, -H * .08, 0, H * .08, [
            (0, QColor(150, 180, 220, 0)), (.5, QColor(150, 180, 220, 18)), (1, QColor(150, 180, 220, 0))]))
        p.restore()
        # crescent moon with its halo
        mx, my = W * .62, max(40, hz * .22)     # clear of the greeting on the left
        mr = max(16, min(W, H) * .028)
        halo = QRadialGradient(mx, my, mr * 7)
        halo.setColorAt(0, QColor(255, 240, 200, 71)); halo.setColorAt(1, QColor(255, 240, 200, 0))
        p.fillRect(QRectF(mx - mr * 7, my - mr * 7, mr * 14, mr * 14), QBrush(halo))
        moon = _crescent(mr, dpr * PARALLAX_SCALE)
        s = moon.width() / moon.devicePixelRatio()
        p.drawImage(QPointF(mx - s / 2, my - s / 2), moon)
    return stars


def _ground(p: QPainter, cam: Cam, day: bool):
    """the land from the horizon down: hazy far off, darker and greener close by"""
    W, H = cam.W, cam.H
    hz = cam.horizon()
    stops = ([(0, QColor("#c9a27c")), (.12, QColor("#7d6a58")), (.45, QColor("#4c4a3e")), (1, QColor("#2c2e26"))]
             if day else [(0, QColor("#0d3640")), (.2, QColor("#06212a")), (1, QColor("#020c10"))])
    p.fillRect(QRectF(0, hz, W, H - hz), _grad(0, hz, 0, H, stops))
    p.setPen(_NOPEN)
    p.setBrush(QColor(70, 96, 52, 140) if day else QColor(10, 50, 44, 128))
    for i in range(40):                    # patches of green between the roads
        x, z, r = (rnd(i + 8000) - .5) * 26, .2 + rnd(i + 8100) * 3.2, .25 + rnd(i + 8200) * .5
        c = cam.P(x, G, z)
        if c[2] < .5:
            continue
        p.drawEllipse(QPointF(c[0], c[1]), r * c[3], r * c[3] * .25)


HAZE_DAY, DUSK_SKY, COOL_SKY = (214, 176, 140), (250, 206, 150), (140, 164, 188)


def _city(p: QPainter, cam: Cam, day: bool, labels: bool = True) -> float:
    """Every face, far to near. Returns the top of the skyline on screen (the
    plane and birds only fly above it)."""
    mdl = model()
    X, Y, Z, _S = cam.Pa(mdl.pts)
    X, Y, Z = X.tolist(), Y.tolist(), Z.tolist()
    ccx = -DIST * cam.cp * cam.sy
    ccy = -DIST * cam.sp
    ccz = -DIST * cam.cp * cam.cy
    items = []
    for f in mdl.faces:
        i0, n = f.i0, f.n
        if f.side and f.nrm[0] * (ccx - f.mid[0]) + f.nrm[1] * (ccz - f.mid[1]) <= 0:
            continue
        if f.top is not None and ccy < f.top:
            continue
        zs = Z[i0:i0 + n]
        d = sum(zs) / n
        if not f.mast and min(zs) < .4:
            continue
        items.append((d, f))
    items.sort(key=lambda o: -o[0])

    sky_top = cam.H
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    night_floor_pen_col = JADE
    for d, f in items:
        haze = max(0.0, min(.82, (d - 8) / 17))
        hz = max(0.0, min(.55, (d - 10) / 24)) if day else haze
        i0 = f.i0
        if f.mast:
            ax, ay, bx, by = X[i0], Y[i0], X[i0 + 1], Y[i0 + 1]
            sky_top = min(sky_top, by)
            p.setPen(QPen(rgba(mix(f.c, HAZE_DAY, haze)) if day else rgba(EMAS, .8), 1.2))
            p.drawLine(QLineF(ax, ay, bx, by))
            continue
        pts = [(X[k], Y[k]) for k in range(i0, i0 + f.n)]
        for q in pts:
            if q[1] < sky_top:
                sky_top = q[1]
        poly = QPolygonF([QPointF(x, y) for x, y in pts])
        mat = f.mat
        if day:
            base = mix(f.c, HAZE_DAY, hz)
            if f.side:
                # bottom-to-top shading: dark at the foot (the streets are in shadow), sky reflected higher up
                p0, p1, p2, p3 = pts
                g = QLinearGradient((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2, (p3[0] + p2[0]) / 2, (p3[1] + p2[1]) / 2)
                refl = mix(DUSK_SKY if f.lit > .35 else COOL_SKY, HAZE_DAY, hz)
                g.setColorAt(0, rgba(mix(base, (20, 16, 18), .6 * (1 - hz))))
                g.setColorAt(.2, rgba(base))
                if mat["glass"]:
                    g.setColorAt(.62, rgba(mix(base, refl, .22)))
                    if f.lit > .7:
                        g.setColorAt(.82, rgba(mix(base, (255, 236, 196), .55 * (1 - hz))))   # sun glint
                    g.setColorAt(1, rgba(mix(base, refl, .45)))
                else:
                    g.setColorAt(1, rgba(mix(base, (255, 232, 200), .16 * f.lit)))
                brush = QBrush(g)
            else:
                brush = QBrush(rgba(mix(base, (255, 226, 186), .12)))
            if hz < .7:
                pen = QPen(rgba(mix(f.c, (20, 22, 28), .45), .45 * (1 - hz)), .6)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            else:
                pen = _NOPEN
            p.setPen(pen); p.setBrush(brush)
            p.drawPolygon(poly)
            # warm rim light along the sunward edge
            if f.side and f.lit > .5 and hz < .6:
                e = (pts[0], pts[3]) if pts[0][0] < pts[1][0] else (pts[1], pts[2])
                p.setPen(QPen(rgba((255, 214, 150), (f.lit - .5) * 1.4 * (1 - hz)), 1.1))
                p.drawLine(QLineF(e[0][0], e[0][1], e[1][0], e[1][1]))
        else:
            k = sum(f.c) / 765
            pen = QPen(rgba(JADE, .55 * (1 - haze * .8)), .7)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen); p.setBrush(rgba(mix((3, 22, 28), (10, 52, 58), k), .94))
            p.drawPolygon(poly)
        if not f.side or not f.floors:
            continue
        p0, p1, p2, p3 = pts
        hgt, wid = abs(p3[1] - p0[1]), abs(p1[0] - p0[0])
        if hgt < 10:
            continue
        solid = not mat["glass"]
        n = min(f.floors, int(hgt // 3))
        a = mat["line"] * (1 - hz) * (1.4 if solid else 1) if day else .22 * (1 - haze * .8)
        if a < .03:
            continue
        lines = []
        for kk in range(1, n):
            u = kk / n
            lines.append(QLineF(p0[0] + (p3[0] - p0[0]) * u, p0[1] + (p3[1] - p0[1]) * u,
                                p1[0] + (p2[0] - p1[0]) * u, p1[1] + (p2[1] - p1[1]) * u))
        mm = min(mat["mull"], int(wid // 4))
        for kk in range(1, mm):
            u = kk / mm
            lines.append(QLineF(p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u,
                                p3[0] + (p2[0] - p3[0]) * u, p3[1] + (p2[1] - p3[1]) * u))
        if lines:
            p.setPen(QPen(QColor(26, 28, 36, int(min(.6, a) * 255)) if day else rgba(night_floor_pen_col, a),
                          .9 if day and solid else .6))
            p.drawLines(lines)
        # lit windows: many at night, a few in the shaded faces at dusk
        want = (3 if f.lit < .3 else 0) if day else 7
        if wid <= 3:
            continue
        for kk in range(want):
            s = f.seed * 7 + kk
            if rnd(s + 9) < (.55 if day else .35):
                continue
            u, v = rnd(s), .08 + rnd(s + .3) * .9
            x = p0[0] + (p1[0] - p0[0]) * u + (p3[0] - p0[0]) * v
            y = p0[1] + (p1[1] - p0[1]) * u + (p3[1] - p0[1]) * v
            c = rgba((255, 206, 130), .75 * (1 - hz)) if day else \
                rgba(EMAS if rnd(s + 1) > .3 else PUTIH, .85 * (1 - haze))
            p.fillRect(QRectF(x - 1, y - 1, 2, 2), c)

    W, H = cam.W, cam.H
    # the highway in front of the city
    hw = HIGHWAY
    q = [cam.P(hw["x1"], G, hw["z"] - .1), cam.P(hw["x2"], G, hw["z"] - .1),
         cam.P(hw["x2"], G, hw["z"] + .18), cam.P(hw["x1"], G, hw["z"] + .18)]
    p.setPen(_NOPEN)
    p.setBrush(QColor(46, 40, 40, 230) if day else QColor(6, 24, 28, 242))
    p.drawPolygon(QPolygonF([QPointF(a[0], a[1]) for a in q]))
    # haze lying in the streets
    hy = cam.horizon()
    # (the mockup stops this band dead at hy + 20, which leaves a hard line
    # across every tower; here it fades out over another 40 px instead)
    top = hy - H * (.12 if day else .08)
    lo, hi = (QColor(240, 200, 150, 0), QColor(240, 196, 146, 77)) if day else (rgba(JADE, 0), rgba(JADE, .12))
    end = QColor(hi); end.setAlpha(0)
    p.fillRect(QRectF(0, top, W, hy + 60 - top), _grad(0, top, 0, hy + 60, [
        (0, lo), ((hy + 20 - top) / (hy + 60 - top), hi), (1, end)]))
    font_ = font(13, QFont.Weight.DemiBold)
    fm = QFontMetricsF(font_)
    p.setFont(font_)
    for s, x, y, z in (mdl.labels if labels else ()):
        a = cam.P(x, y, z)
        x0 = a[0] - fm.horizontalAdvance(s) / 2
        if day:      # a faint shadow: white on the bright sky by the sun is lost otherwise
            p.setPen(QColor(60, 36, 16, 110))
            p.drawText(QPointF(x0 + 1, a[1] + 1), s)
        p.setPen(QColor(255, 248, 235, 242) if day else rgba(EMAS, .95))
        p.drawText(QPointF(x0, a[1]), s)
    return sky_top


def landmark_labels(cam: Cam) -> list:
    """(name, x, y) of each landmark's name in scene coordinates."""
    return [(s,) + tuple(cam.P(x, y, z)[:2]) for s, x, y, z in model().labels]


def _quad(p, a, b, c, d):
    p.drawPolygon(QPolygonF([QPointF(a[0], a[1]), QPointF(b[0], b[1]), QPointF(c[0], c[1]), QPointF(d[0], d[1])]))


def _roads(p: QPainter, cam: Cam, day: bool):
    """road surfaces, the elevated deck and its pillars, the lane markings"""
    P = cam.P
    for r in ROADS:
        y, z, w = G + r["y"], r["z"], r["w"]
        a, b = P(-14, y, z - w / 2), P(14, y, z - w / 2)
        c, d = P(14, y, z + w / 2), P(-14, y, z + w / 2)
        p.setPen(_NOPEN)
        p.setBrush(QColor(52, 48, 50, 242) if day else QColor(8, 22, 26, 245))
        _quad(p, a, b, c, d)
        if r.get("elevated"):
            p.setBrush(QColor(150, 140, 132, 230) if day else QColor(30, 70, 76, 230))
            _quad(p, a, b, P(14, y - .04, z - w / 2), P(-14, y - .04, z - w / 2))
            pc = QColor(120, 112, 106, 230) if day else QColor(40, 90, 96, 230)
            for x in frange(-13, 13, 1.6):
                t, u = P(x, y - .04, z), P(x, G, z)
                p.setPen(QPen(pc, max(1, t[3] / 60)))
                p.drawLine(QLineF(t[0], t[1], u[0], u[1]))
        pen = QPen(QColor(240, 230, 210, 140) if day else QColor(120, 200, 200, 89), 1)
        pen.setDashPattern([6, 8])
        p.setPen(pen)
        m1, m2 = P(-14, y + .001, z), P(14, y + .001, z)
        p.drawLine(QLineF(m1[0], m1[1], m2[0], m2[1]))


def render_backdrop(W: int, H: int, dpr: float, mode: str, labels: bool = True):
    """Sky, ground, city and road surfaces in one pixmap, PARALLAX_SCALE larger
    than the widget. Returns (pixmap, sky_top, stars) — the stars that
    twinkle later, as (x, y, phase, brightness) in scene coordinates."""
    W, H = max(1, int(W)), max(1, int(H))
    day = mode != "night"
    cam = Cam(W, H)
    k = PARALLAX_SCALE
    img = QImage(math.ceil(W * k * dpr), math.ceil(H * k * dpr), _FMT)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(dpr * k, dpr * k)
    stars = _sky(p, cam, day, dpr)
    _ground(p, cam, day)
    sky_top = _city(p, cam, day, labels)
    _roads(p, cam, day)
    p.end()
    img = img.convertToFormat(QImage.Format.Format_RGB32)
    img.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(img), sky_top, stars
