"""gui/kl_scene.py — PAK ABU: Limah over the Kuala Lumpur skyline.

A painted, gently moving 3D view of KL (golden hour or night) with:

    traffic       ~150 cars on three roads, an elevated deck and a monorail
    billboards    six digital boards showing Malaysian food, history and
                  places (gui/kl_art.py), mapped onto each sign in perspective
    tags          glass labels hanging over landmarks on dotted light stems
                  (gold price over Exchange 106, prayer times over Menara KL...);
                  clicking one emits tag_clicked(id)
    Limah         a line of light near the foot with an orb in the middle; it
                  moves with her voice and says what she is doing

Speed: the city (sky, ground, ~6000 faces, road surfaces) is painted once per
size and mode by gui/kl_city.py and blitted; a frame draws only what moves,
mostly as small pre-rendered sprites. Billboards repaint at most ~8 times a
second each, two per frame at most. The timer stops while hidden and follows
LOOK.motion (off = one still frame, calm = slower clock).

Qt thread only. No network, no threads. Ported from
reports/mockups/kl3d.html (pins(), streets(), life(), voiceWave()).
"""
from __future__ import annotations

import math
import time
import weakref

import numpy as np
from PyQt6.QtCore import QLineF, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QImage, QLinearGradient,
                         QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRadialGradient,
                         QRegion, QTransform)
from PyQt6.QtWidgets import QWidget

from gui import kl_art, kl_city
from gui.kl_city import BOARDS, G, M, PARALLAX_SCALE, RAIL, ROADS, Cam, rnd
from gui.style import px_font

try:
    from gui.look import LOOK
except Exception:                                   # pragma: no cover
    LOOK = None

_FMT = QImage.Format.Format_ARGB32_Premultiplied
_NOPEN = QPen(Qt.PenStyle.NoPen)
TAU = math.tau

# where each tag hangs: over the landmark that suits it
ANCHORS = {
    "emas":  (-3.4, G + 445 * M + .05, 7.6),        # The Exchange 106, the financial district
    "mel":   (1.5, G + 452 * M + .1, 8.5),          # KLCC
    "solat": (6.4, G + .22 + 421 * M + .05, 10),    # Menara KL
    "jalan": (-1.2, G + .02, 3.05),                 # the highway in front
    "akaun": (4.6, G + 679 * M + .05, 7.2),         # Merdeka 118
}
TAG_ORDER = list(ANCHORS)
DEFAULT_LABELS = {"idle": "Limah · sedia membantu", "listen": "Limah sedang mendengar…",
                  "think": "Limah sedang berfikir…", "speak": "Limah sedang bercakap"}
# red aircraft-warning lights on the tallest towers
BEACONS = [(1.5 - .33, 8.5, 452 * M), (1.5 + .33, 8.5, 452 * M), (4.6, 7.2, 679 * M),
           (-3.4, 7.6, 445 * M), (6.4, 10, .22 + 421 * M)]
_CAR_COLS = [(200, 40, 40), (230, 230, 228), (40, 44, 52), (70, 90, 140), (160, 160, 166), (230, 190, 60)]
HEAD, TAIL = (255, 244, 220), (255, 60, 50)
FRAME_S = 0.033
BOARD_EVERY = 0.125                                 # a board repaints at most 8x a second
BOARDS_PER_FRAME = 2


def _motion() -> float:
    try:
        return float(LOOK.motion) if LOOK is not None else 1.0
    except Exception:
        return 1.0


def _glow(rgb, a: float, r: float, dpr: float) -> QPixmap:
    """A soft round light of radius r (logical px), drawn once and blitted:
    radial gradients per car per frame would cost far too much in Python."""
    n = max(2, math.ceil(2 * r * dpr))
    img = QImage(n, n, _FMT)
    img.fill(0)
    q = QPainter(img)
    g = QRadialGradient(n / 2, n / 2, n / 2)
    g.setColorAt(0, QColor(rgb[0], rgb[1], rgb[2], int(255 * a)))
    g.setColorAt(1, QColor(rgb[0], rgb[1], rgb[2], 0))
    q.fillRect(0, 0, n, n, QBrush(g))
    q.end()
    img.setDevicePixelRatio(n / (2 * r))
    return QPixmap.fromImage(img)


def _streak(rgb, length: float, width: float, head_right: bool, dpr: float) -> QPixmap:
    """a car's light trail at night: bright at the car, fading behind it"""
    w, h = max(2, math.ceil(length * dpr)), max(1, math.ceil(width * dpr))
    img = QImage(w, h, _FMT)
    img.fill(0)
    q = QPainter(img)
    g = QLinearGradient(w if head_right else 0, 0, 0 if head_right else w, 0)
    g.setColorAt(0, QColor(rgb[0], rgb[1], rgb[2], 230))
    g.setColorAt(1, QColor(rgb[0], rgb[1], rgb[2], 0))
    q.fillRect(0, 0, w, h, QBrush(g))
    q.end()
    img.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(img)


class _Traffic:
    """Every car's lane, direction, offset, speed and colour, as arrays, so
    one numpy line moves them all."""

    def __init__(self):
        self.roads = []
        for ri, r in enumerate(ROADS):
            nl = len(r["lanes"])
            lane, dirs, off, v, colr, big = [], [], [], [], [], []
            for i in range(r["cars"]):
                s = ri * 1000 + i
                ln = i % nl
                lane.append(ln)
                dirs.append(1 if ln < nl / 2 else -1)
                off.append(rnd(s + 6000) * 26)
                v.append(r["v"] * (.7 + rnd(s + 6100) * .6))
                colr.append(QColor(*_CAR_COLS[math.floor(rnd(s + 6200) * 6)]))
                big.append(rnd(s + 6300) > .86)
            self.roads.append({"lane": lane, "dir": np.array(dirs, float), "dirs": dirs,
                               "off": np.array(off), "v": np.array(v), "col": colr, "big": big})

    @staticmethod
    def xs(road, t: float) -> list:
        # traffic bunches and flows a little, like a real road
        x = road["off"] + t * road["v"] * road["dir"] + np.sin(t * .3 + road["off"]) * .3
        return (np.mod(x, 26) - 13).tolist()


_TRAFFIC: _Traffic | None = None


class _Geo:
    """Everything about the street layer that depends only on the size:
    each lane's scale and screen row, the rail, the board frames."""

    def __init__(self, W: int, H: int, dpr: float):
        self.W, self.H, self.dpr = W, H, dpr
        cam = self.cam = Cam(W, H)
        P = cam.P
        self.lanes = []                     # per road: list of (y, s) per lane
        for r in ROADS:
            row = []
            for dz in r["lanes"]:
                a = P(0, G + r["y"] + .012, r["z"] + dz)
                row.append((a[1], a[3]))
            self.lanes.append(row)
        self.cx = cam.cx
        # monorail: beam and pillars as one batch of lines
        ra, rb = P(-14, G + RAIL["y"], RAIL["z"]), P(14, G + RAIL["y"], RAIL["z"])
        self.rail_beam = (QLineF(ra[0], ra[1], rb[0], rb[1]), max(2, ra[3] / 40))
        self.rail_pillars = []
        for x in kl_city.frange(-13, 13, 2.2):
            p, q = P(x, G + RAIL["y"], RAIL["z"]), P(x, G, RAIL["z"])
            self.rail_pillars.append(QLineF(p[0], p[1], q[0], q[1]))
        self.rail_pw = max(1, P(0, G + RAIL["y"], RAIL["z"])[3] / 80)
        rr = P(0, G + RAIL["y"] + .005, RAIL["z"])
        self.rail_y, self.rail_s = rr[1], rr[3]
        self.rail_top = P(0, G + RAIL["y"] + .095, RAIL["z"])[1]
        self.rail_win = (P(0, G + RAIL["y"] + .05, RAIL["z"])[1], P(0, G + RAIL["y"] + .075, RAIL["z"])[1])
        # billboards: frame, poles, the screen's corners and its image size
        self.boards = []
        for i, (x, z, w, h, pole, _kind) in enumerate(BOARDS):
            y0 = G + pole
            a, b = P(x - w / 2, y0, z), P(x + w / 2, y0, z)
            c, d = P(x + w / 2, y0 + h, z), P(x - w / 2, y0 + h, z)
            if a[2] < .5:
                continue
            poles = []
            if pole > .02:
                p1, p2 = P(x - w * .25, G, z), P(x + w * .25, G, z)
                poles = [QLineF(p1[0], p1[1], p1[0], a[1]), QLineF(p2[0], p2[1], p2[0], b[1])]
            ix, iy = .04, .07
            A = P(x - w / 2 + w * ix, y0 + h * iy, z)
            B = P(x + w / 2 - w * ix, y0 + h * iy, z)
            D = P(x - w / 2 + w * ix, y0 + h * (1 - iy), z)
            TR = (D[0] + B[0] - A[0], D[1] + B[1] - A[1])
            sw, sh = math.hypot(B[0] - A[0], B[1] - A[1]), math.hypot(A[0] - D[0], A[1] - D[1])
            iw = max(16, math.ceil(sw * PARALLAX_SCALE * dpr))
            ih = max(8, math.ceil(sh * PARALLAX_SCALE * dpr))
            src = QPolygonF([QPointF(0, 0), QPointF(iw, 0), QPointF(iw, ih), QPointF(0, ih)])
            dst = QPolygonF([QPointF(D[0], D[1]), QPointF(*TR), QPointF(B[0], B[1]), QPointF(A[0], A[1])])
            tr = QTransform()
            QTransform.quadToQuad(src, dst, tr)
            m, gnd = P(x, y0 + h / 2, z), P(x, G, z + .1)
            span = abs(b[0] - a[0])
            self.boards.append({
                "i": i, "frame": QPolygonF([QPointF(q[0], q[1]) for q in (a, b, c, d)]),
                "poles": poles, "pole_w": max(1, a[3] / 90), "frame_w": max(1.2, a[3] / 70),
                "tr": tr, "iw": iw, "ih": ih,
                "glow": [((m[0], m[1]), span * 1.1, (120, 200, 255), .12),
                         ((gnd[0], gnd[1]), span * .8, (255, 220, 180), .1)],
            })
        self.beacons = [P(x, G + h, z)[:2] for x, z, h in BEACONS]
        self.anchors = {k: (P(*v)[:2], v) for k, v in ANCHORS.items()}


class KLScene(QWidget):
    """The KL skyline with traffic, billboards, landmark tags and Limah's
    voice wave. See the module docstring."""

    tag_clicked = pyqtSignal(str)
    WAVE_POINTS = 61                                # points along each line of the voice wave

    def __init__(self, parent=None):
        super().__init__(parent)
        global _TRAFFIC
        if _TRAFFIC is None:
            _TRAFFIC = _Traffic()
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._mode = "day"
        self._state = "idle"
        self._target = 0.0
        self._voice = 0.0
        self._tags: dict = {}
        self._picked: str | None = None
        self._labels = dict(DEFAULT_LABELS)
        self._wave_y = 150
        self._par = [0.0, 0.0, 0.0, 0.0]            # x, y, target x, target y
        self._t = 12.0                              # scene clock, seconds
        self._last = None
        self._ads = kl_art.AdPainter()
        self._cache = None
        self._cache_key = None
        self._sky_top = 0.0
        self._stars: list = []
        self._geo: _Geo | None = None
        self._geo_key = None
        self._sprites: dict = {}
        self._sprite_key = None
        self._board_img: dict = {}
        self._board_t: dict = {}
        self._tag_pix: dict = {}
        self._press = None
        self._solid: list = []                      # nearly opaque cards: not repainted every frame
        self._names_img = None
        self._names_key = None
        self.names_builds = 0                       # how many times the names layer was drawn (tests)
        self._timer = QTimer(self)
        self._timer.setInterval(int(FRAME_S * 1000))
        self._timer.timeout.connect(self._tick)
        if LOOK is not None:
            ref = weakref.WeakMethod(self._look_changed)

            def _listener(key, ref=ref):
                fn = ref()
                if fn is not None:
                    fn(key)
            try:
                LOOK.on_change(_listener)
            except Exception:
                pass

    # ── public API ──────────────────────────────────────────────────────────
    def set_mode(self, mode: str) -> None:
        mode = "night" if str(mode).lower() == "night" else "day"
        if mode != self._mode:
            self._mode = mode
            self._cache_key = None
            self._tag_pix.clear()
            self.update()

    def set_state(self, state: str) -> None:
        self._state = state if state in DEFAULT_LABELS else "idle"
        self.update()

    def set_voice(self, level: float) -> None:
        try:
            v = float(level)
        except (TypeError, ValueError):
            v = 0.0
        self._target = 0.0 if v != v else max(0.0, min(1.0, v))
        if not self._timer.isActive():              # still frame: no easing to wait for
            self._voice = self._target
            self.update()

    def set_tags(self, tags: dict) -> None:
        out = {}
        if isinstance(tags, dict):
            for k, v in tags.items():
                if k not in ANCHORS:
                    continue
                if isinstance(v, (tuple, list)):
                    label = str(v[0]) if len(v) > 0 and v[0] is not None else k
                    sub = str(v[1]) if len(v) > 1 and v[1] is not None else ""
                else:
                    label, sub = (str(v) if v is not None else k), ""
                out[k] = (label, sub)
        self._tags = out
        if self._picked not in out:
            self._picked = None
        self._tag_pix.clear()
        self.update()

    def set_cards(self, cards: list) -> None:
        self._ads.set_cards(kl_art.DEFAULT_CARDS if cards is None else cards)
        self._board_t.clear()
        self.update()

    def set_labels(self, status: dict) -> None:
        if isinstance(status, dict):
            for k, v in status.items():
                if k in DEFAULT_LABELS and v is not None:
                    self._labels[k] = str(v)
            self.update()

    def set_avoid(self, rects) -> None:
        """Screen rectangles covered by cards: names and tags that would
        land under one are left out rather than peek out round its edge."""
        self._avoid = [QRectF(r) for r in (rects or [])]
        self.update()

    def set_solid(self, rects) -> None:
        """Cards solid enough that the city hardly shows through (the chat,
        Today). An animation frame repaints round them, not under them, so the
        card and everything in it is not redrawn 30 times a second for
        nothing. A card still repaints whenever it changes itself."""
        self._solid = [QRect(r) for r in (rects or [])]

    def frame_region(self) -> QRegion:
        reg = QRegion(self.rect())
        for r in self._solid:
            reg = reg.subtracted(QRegion(r))
        return reg

    def _covered(self, sx, sy, w, h) -> bool:
        """True when a box of w x h at scene point (sx, sy), in the scaled
        city's coordinates, overlaps a card on screen."""
        avoid = getattr(self, "_avoid", None)
        if not avoid:
            return False
        ox, oy = getattr(self, "_oxy", (0.0, 0.0))
        k = PARALLAX_SCALE
        box = QRectF(ox + sx * k, oy + sy * k, w * k, h * k).adjusted(-6, -6, 6, 6)
        return any(box.intersects(r) for r in avoid)

    def set_wave_y(self, from_bottom: int) -> None:
        try:
            self._wave_y = max(0, int(from_bottom))
        except (TypeError, ValueError):
            return
        self.update()

    def tag_at(self, x, y) -> str | None:
        """The tag within 50 px of (x, y), nearest first, as the mockup's click."""
        best, bd = None, 50.0
        for tid, sx, sy in self._tag_points(self._t, self.width(), self.height()):
            d = math.hypot(sx - x, sy - y)
            if d < bd:
                best, bd = tid, d
        return best

    def frame_ms(self, n: int = 20) -> float:
        """Average milliseconds to paint one frame at the current size. The
        cached city and one warm-up frame (first board, tag and card images)
        are built first, outside the timing: they happen once, not per frame."""
        W, H = max(1, self.width()), max(1, self.height())
        dpr = self.devicePixelRatioF() or 1.0
        img = QImage(math.ceil(W * dpr), math.ceil(H * dpr), _FMT)
        img.setDevicePixelRatio(dpr)
        self._ensure(W, H, dpr)
        p = QPainter(img)
        self._render(p, W, H, dpr, self._t)
        p.end()
        n = max(1, int(n))
        total = 0.0
        for i in range(n):
            t0 = time.perf_counter()
            p = QPainter(img)
            self._render(p, W, H, dpr, self._t + (i + 1) * FRAME_S)
            p.end()
            total += time.perf_counter() - t0
        return total / n * 1000

    # ── timer, visibility, input ────────────────────────────────────────────
    def _look_changed(self, key) -> None:
        if key == "motion" and self.isVisible():
            self._start_or_stop()

    def _start_or_stop(self) -> None:
        if _motion() > 0 and self.isVisible():
            if not self._timer.isActive():
                self._last = time.monotonic()
                self._timer.start()
        else:
            self._timer.stop()
            self._voice = self._target
            self.update()

    def showEvent(self, e):
        super().showEvent(e)
        self._start_or_stop()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()

    def _tick(self) -> None:
        m = _motion()
        if m <= 0:
            self._start_or_stop()
            return
        now = time.monotonic()
        dt = 0.0 if self._last is None else max(0.0, min(.25, now - self._last))
        self._last = now
        self._t += dt * m
        self._voice += (self._target - self._voice) * .12
        par = self._par
        par[0] += (par[2] - par[0]) * .05
        par[1] += (par[3] - par[1]) * .05
        self.update(self.frame_region())

    def mouseMoveEvent(self, e):
        W, H = max(1, self.width()), max(1, self.height())
        pos = e.position()
        self._par[2] = (pos.x() / W - .5) * 2
        self._par[3] = (pos.y() / H - .5) * 2
        if self._press is not None:
            self._press[2] += abs(pos.x() - self._press[0]) + abs(pos.y() - self._press[1])
            self._press[0], self._press[1] = pos.x(), pos.y()
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self._par[2] = self._par[3] = 0.0
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            pos = e.position()
            self._press = [pos.x(), pos.y(), 0.0]
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        press, self._press = self._press, None
        if e.button() == Qt.MouseButton.LeftButton and press is not None and press[2] < 6:
            pos = e.position()
            tid = self.tag_at(pos.x(), pos.y())
            if tid:
                self._picked = None if self._picked == tid else tid
                self._tag_pix.clear()
                self.update()
                self.tag_clicked.emit(tid)
        super().mouseReleaseEvent(e)

    # ── caches ──────────────────────────────────────────────────────────────
    def _ensure(self, W: int, H: int, dpr: float) -> None:
        gkey = (W, H, round(dpr, 3))
        if self._geo_key != gkey:
            self._geo = _Geo(W, H, dpr)
            self._geo_key = gkey
            self._board_img.clear()
            self._board_t.clear()
            self._tag_pix.clear()
            self._sprite_key = None
        key = gkey + (self._mode,)
        if self._cache_key != key:
            self._cache, self._sky_top, self._stars = kl_city.render_backdrop(W, H, dpr, self._mode, labels=False)
            self._cache_key = key
            if self._mode == "night":
                self._bake_board_glow(dpr)
        if self._sprite_key != key:
            self._sprites = self._make_sprites(dpr)
            self._sprite_key = key

    def _bake_board_glow(self, dpr: float) -> None:
        """At night the screens light the air and the ground round them. That
        light never moves, so it goes into the cached city instead of being
        blended every frame (large soft sprites were the costliest thing)."""
        p = QPainter(self._cache)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.scale(PARALLAX_SCALE, PARALLAX_SCALE)
        for b in self._geo.boards:
            for (x, y), r, rgb, a in b["glow"]:
                pm = _glow(rgb, a, r, dpr * .5)
                p.drawPixmap(QRectF(x - r, y - r, 2 * r, 2 * r), pm, QRectF(pm.rect()))
        p.end()

    def _make_sprites(self, dpr: float) -> dict:
        """Glow sprites sized for each lane (a lane keeps one scale), so a
        frame blits them without scaling."""
        day = self._mode == "day"
        k = dpr * PARALLAX_SCALE
        sp = {"lanes": []}
        for ri, r in enumerate(ROADS):
            row = []
            nl = len(r["lanes"])
            for li, (_y, s) in enumerate(self._geo.lanes[ri]):
                head = li < nl / 2
                rgb = HEAD if head else TAIL
                gr = max(3, s * .05)
                pm = _glow(rgb, .55 if day else .9, gr, k)
                lane = {"glow": pm, "gr": gr, "src": QRectF(pm.rect()), "k": 2 * gr / pm.width()}
                if not day:
                    w = max(1.2, s * .02)
                    lane["streak"] = {big: _streak(rgb, (.14 if big else .07) * 4 * s, w, head, k)
                                      for big in (False, True)}
                    lane["sw"] = w
                    lane["sl"] = {b: pm.width() / pm.devicePixelRatio() for b, pm in lane["streak"].items()}
                row.append(lane)
            sp["lanes"].append(row)
        sp["beacon"] = _glow((255, 60, 50), 1, 6, k)
        sp["orb"] = _glow((79, 227, 208), 1, 60, dpr)
        return sp

    def _offset(self, W, H, dpr):
        """the parallax shift of the city layer, snapped to device pixels so
        the cached picture is a plain blit"""
        bx, by = -self._par[0] * 7, -self._par[1] * 4
        ox, oy = bx - W * .01, by - H * .01
        return round(ox * dpr) / dpr, round(oy * dpr) / dpr

    # ── one frame ───────────────────────────────────────────────────────────
    def paintEvent(self, e):
        W, H = max(1, self.width()), max(1, self.height())
        dpr = self.devicePixelRatioF() or 1.0
        p = QPainter(self)
        try:
            self._render(p, W, H, dpr, self._t)
        except Exception as ex:                     # never leave the area unpainted
            print(f"[KLScene] paint failed: {ex}")
            p.fillRect(self.rect(), QColor(4, 22, 29))
        finally:
            p.end()

    def _render(self, p: QPainter, W: int, H: int, dpr: float, t: float) -> None:
        self._ensure(W, H, dpr)
        ox, oy = self._offset(W, H, dpr)
        self._oxy = (ox, oy)
        p.drawPixmap(QPointF(ox, oy), self._cache)
        p.save()
        p.translate(ox, oy)
        p.scale(PARALLAX_SCALE, PARALLAX_SCALE)     # streets and tags ride with the city
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        day = self._mode == "day"
        self._life(p, t, W, H, day)
        self._cars(p, t, day)
        self._rail(p, t, day)
        self._boards(p, t, day)
        self._pins(p, t, day)
        p.restore()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._wave(p, t, W, H, day)

    def _life(self, p, t, W, H, day):
        g, sp = self._geo, self._sprites
        if math.sin(t * 2.4) > .2:                  # aircraft-warning lights blink
            pm = sp["beacon"]
            for x, y in g.beacons:
                p.drawPixmap(QPointF(x - 6, y - 6), pm)
        # a plane crossing high up, every 40 seconds
        pt = (t % 40) / 40
        px, py = W * (-.05 + pt * 1.1), H * .1 + pt * H * .04
        if py < self._sky_top - 10:
            if day:
                p.setPen(QPen(QColor(255, 245, 235, 89), 1.2))
                p.drawLine(QLineF(px - 60, py - 2.2, px, py))
            p.fillRect(QRectF(px - 1, py - 1, 2.5, 2.5),
                       QColor(255, 255, 255, 242) if math.sin(t * 9) > 0 else QColor(255, 80, 70, 242))
        if day:                                     # a flock of birds heading home at dusk
            path = QPainterPath()
            for i in range(7):
                bt = (t * .018 + i * .012) % 1.2
                bx = W * (1.05 - bt)
                by = H * (.24 + math.sin(i * 2.1) * .03) + math.sin(t + i) * 3
                f = math.sin(t * 8 + i) * 2.5
                if by > self._sky_top - 6:
                    continue
                path.moveTo(bx - 5, by - f); path.lineTo(bx, by); path.lineTo(bx + 5, by - f)
            p.setPen(QPen(QColor(40, 32, 30, 178), 1.1)); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        else:                                       # the brightest stars twinkle above the towers
            for x, y, ph, b in self._stars:
                if y > self._sky_top - 8:
                    continue
                k = .5 + .5 * math.sin(t * 1.6 + ph)
                if k < .55:
                    continue
                p.setPen(QPen(QColor(235, 245, 255, max(0, min(255, int(b * (k - .5) * 1.6 * 255)))), .8))
                p.drawLines([QLineF(x - 3, y, x + 3, y), QLineF(x, y - 3, x, y + 3)])

    def _cars(self, p, t, day):
        """bodies by day, light streaks by night; headlights one way, tail lights the other"""
        g, sp = self._geo, self._sprites
        cx = g.cx
        Frag = QPainter.PixmapFragment.create
        for ri, road in enumerate(_TRAFFIC.roads):
            lanes, lsp = g.lanes[ri], sp["lanes"][ri]
            xs = _TRAFFIC.xs(road, t)
            lane_of, dirs, cols, bigs = road["lane"], road["dirs"], road["col"], road["big"]
            glows = [[] for _ in lanes]
            for j, x in enumerate(xs):
                li = lane_of[j]
                ys, s = lanes[li]
                d, big = dirs[j], bigs[j]
                sx = cx + x * s
                if day:
                    ln = (.14 if big else .07) * s
                    w = max(1.5, s * (.045 if big else .03))
                    p.fillRect(QRectF(sx if d < 0 else sx - ln, ys - 1 - w / 2, ln, w), cols[j])
                else:
                    ls = lsp[li]
                    pm = ls["streak"][big]
                    p.drawPixmap(QPointF(sx - ls["sl"][big] if d > 0 else sx, ys - ls["sw"] / 2), pm)
                glows[li].append(QPointF(sx, ys))
            # the lights of a lane in one call: Python per-call cost is what counts here
            for li, pts in enumerate(glows):
                if pts:
                    ls = lsp[li]
                    src, k = ls["src"], ls["k"]
                    p.drawPixmapFragments([Frag(q, src, k, k) for q in pts], ls["glow"])

    def _rail(self, p, t, day):
        """a slim monorail beam and a three-car train running along it"""
        g = self._geo
        c = QColor(190, 184, 176, 242) if day else QColor(60, 120, 128, 242)
        line, w = g.rail_beam
        p.setPen(QPen(c, w)); p.drawLine(line)
        p.setPen(QPen(c, g.rail_pw)); p.drawLines(g.rail_pillars)
        tx = ((t * .5) % 34) - 17
        s, cx = g.rail_s, g.cx
        wy0, wy1 = g.rail_win
        win = QColor(30, 40, 50, 204) if day else QColor(255, 226, 160, 230)
        for k in range(3):
            x1 = tx - k * .36
            x2 = x1 - .33
            a, b = cx + x1 * s, cx + x2 * s
            p.fillRect(QRectF(b, g.rail_top, a - b, g.rail_y - g.rail_top),
                       (QColor("#2f6fb5") if k % 2 else QColor("#e6e1d8")) if day else QColor(30, 70, 80, 242))
            wa, wb = cx + (x1 - .03) * s, cx + (x2 + .03) * s
            p.fillRect(QRectF(min(wa, wb), wy1, abs(wb - wa), max(1, wy0 - wy1)), win)

    def _boards(self, p, t, day):
        g = self._geo
        # repaint the stalest screens, a couple per frame, ~8 times a second each
        due = [b for b in g.boards
               if b["i"] not in self._board_img or not (0 <= t - self._board_t.get(b["i"], -1e9) < BOARD_EVERY)]
        due.sort(key=lambda b: (b["i"] in self._board_img, self._board_t.get(b["i"], -1e9)))
        for n, b in enumerate(due):
            i = b["i"]
            if n >= BOARDS_PER_FRAME and i in self._board_img:
                break
            img = self._board_img.get(i)
            if img is None:
                img = self._board_img[i] = QImage(b["iw"], b["ih"], _FMT)
            self._ads.paint(img, i, t)
            self._board_t[i] = t
        frame_c = QColor(40, 38, 40, 230) if day else QColor(30, 60, 66, 242)
        for b in g.boards:
            # structure: poles, frame and a back box
            if b["poles"]:
                p.setPen(QPen(frame_c, b["pole_w"])); p.drawLines(b["poles"])
            p.setPen(QPen(frame_c, b["frame_w"])); p.setBrush(QColor("#101214"))
            p.drawPolygon(b["frame"])
            # the screen, mapped onto the sign face
            p.save()
            p.setTransform(b["tr"], True)
            p.setOpacity(.92 if day else 1)
            p.drawImage(QPointF(0, 0), self._board_img[b["i"]])
            p.restore()

    def _names(self, p, day):
        """landmark names (KLCC, Merdeka 118...). They only change when the
        size, day/night or the cards change, so they are drawn once into a
        layer the size of the city picture and that layer is blitted with it."""
        avoid = tuple((r.x(), r.y(), r.width(), r.height()) for r in getattr(self, "_avoid", []) or [])
        key = (self._geo_key, day, avoid)
        if self._names_key != key or self._names_img is None:
            cache = self._cache
            img = QImage(cache.width(), cache.height(), _FMT)
            img.setDevicePixelRatio(cache.devicePixelRatio())
            img.fill(0)
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            q.scale(PARALLAX_SCALE, PARALLAX_SCALE)
            self._draw_names(q, day)
            q.end()
            self._names_img = QPixmap.fromImage(img)
            self._names_key = key
            self.names_builds += 1
        ox, oy = getattr(self, "_oxy", (0.0, 0.0))
        p.save()
        p.setWorldTransform(QTransform())           # the layer is in screen pixels, like the city
        p.drawPixmap(QPointF(ox, oy), self._names_img)
        p.restore()

    def _draw_names(self, p, day):
        names = getattr(self, "_name_cache", None)
        if names is None or names[0] != self._geo_key:
            names = (self._geo_key, kl_city.landmark_labels(self._geo.cam))
            self._name_cache = names
        f = kl_art.font(13, QFont.Weight.DemiBold)
        fm = QFontMetricsF(f)
        p.setFont(f)
        for s, x, y in names[1]:
            w = fm.horizontalAdvance(s)
            if self._covered(x - w / 2, y - fm.ascent(), w, fm.height()):
                continue
            if day:
                p.setPen(QColor(60, 36, 16, 110)); p.drawText(QPointF(x - w / 2 + 1, y + 1), s)
            p.setPen(QColor(255, 248, 235, 242) if day else QColor(240, 184, 74, 242))
            p.drawText(QPointF(x - w / 2, y), s)

    # ── tags ────────────────────────────────────────────────────────────────
    def _tag_geom(self, t, W, H):
        """(id, index, roof point, tag point) in scene coordinates"""
        cam = self._geo.cam if self._geo is not None and self._geo.W == W and self._geo.H == H else Cam(W, H)
        out = []
        for i, tid in enumerate(TAG_ORDER):
            if tid not in self._tags:
                continue
            x, y, z = ANCHORS[tid]
            lift = (1.1 if tid == "jalan" else .55) + math.sin(t * .5 + i * 1.3) * .03
            a, b = cam.P(x, y, z), cam.P(x, y + lift, z)
            out.append((tid, i, (a[0], a[1]), (b[0], b[1])))
        return out

    def _tag_points(self, t, W, H):
        W, H = max(1, W), max(1, H)
        dpr = self.devicePixelRatioF() or 1.0
        ox, oy = self._offset(W, H, dpr)
        k = PARALLAX_SCALE
        return [(tid, ox + b[0] * k, oy + (b[1] - 16) * k) for tid, _i, _a, b in self._tag_geom(t, W, H)]

    def _tag_pixmap(self, tid, day, on, dpr):
        key = (tid, day, on)
        hit = self._tag_pix.get(key)
        if hit is not None:
            return hit
        label, sub = self._tags[tid]
        f1, f2 = kl_art.font(13, QFont.Weight.DemiBold), kl_art.font(12)
        m1, m2 = QFontMetricsF(f1), QFontMetricsF(f2)
        w = max(m1.horizontalAdvance(label), m2.horizontalAdvance(sub)) + 22
        h, pad = 38, 22
        k = dpr * PARALLAX_SCALE
        img = QImage(math.ceil((w + 2 * pad) * k), math.ceil((h + 2 * pad) * k), _FMT)
        img.fill(0)
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.scale(k, k)
        box = QRectF(pad, pad, w, h)
        q.setPen(_NOPEN)
        q.setBrush(QColor(40, 20, 0, 89) if day else QColor(79, 227, 208, 115))
        q.drawRoundedRect(box, 6, 6)
        q.end()
        img = kl_city.blur(img, (18 if on else 10) / 2 * k)    # the glass casts a soft shadow
        q = QPainter(img)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        q.scale(k, k)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        q.setPen(_NOPEN); q.setBrush(QColor(20, 36, 44, 158) if day else QColor(4, 26, 32, 199))
        q.drawRoundedRect(box, 6, 6)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        q.setPen(QPen(QColor(240, 184, 74) if on else QColor(255, 236, 200, 140) if day else QColor(79, 227, 208, 178),
                      1.6 if on else 1))
        q.setBrush(Qt.BrushStyle.NoBrush)
        q.drawRoundedRect(box, 6, 6)
        cx = pad + w / 2
        q.setFont(f1); q.setPen(QColor("#f0b84a") if on else QColor("#7ef0e0"))
        q.drawText(QPointF(cx - m1.horizontalAdvance(label) / 2, pad + 16), label)
        q.setFont(f2); q.setPen(QColor(240, 248, 246, 235))
        q.drawText(QPointF(cx - m2.horizontalAdvance(sub) / 2, pad + 31), sub)
        q.end()
        img.setDevicePixelRatio(k)
        hit = (QPixmap.fromImage(img), w, h, pad)
        self._tag_pix[key] = hit
        return hit

    def _pins(self, p, t, day):
        if not self._tags:
            return
        dpr = self._geo.dpr
        stem = QPen(QColor(255, 246, 230, 178) if day else QColor(79, 227, 208, 153), 1)
        stem.setDashPattern([2, 3])
        ring = QPen(QColor(255, 226, 160, 230) if day else QColor(79, 227, 208, 230), 1.2)
        self._names(p, day)
        for tid, i, a, b in self._tag_geom(t, self._geo.W, self._geo.H):
            pm, w, h, pad = self._tag_pixmap(tid, day, self._picked == tid, dpr)
            if self._covered(b[0] - w / 2, b[1] - h, w, h):
                continue
            # the stem: a fine light line rising off the roof, with a pulse travelling up it
            p.setPen(stem); p.drawLine(QLineF(a[0], a[1], b[0], b[1]))
            u = (t * .35 + i * .2) % 1
            py = a[1] + (b[1] - a[1]) * u
            p.setPen(_NOPEN)
            p.setBrush(QColor(255, 236, 190, int(255 * (1 - u))) if day else QColor(140, 250, 235, int(255 * (1 - u))))
            p.drawEllipse(QPointF(a[0], py), 1.8, 1.8)
            # a small ring on the roof, breathing
            r = 3 + math.sin(t * 1.5 + i)
            p.setPen(ring); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(a[0], a[1]), r * 1.6, r * .6)
            # the tag itself: frosted glass with the module and its figure
            p.drawPixmap(QPointF(b[0] - w / 2 - pad, b[1] - h - pad), pm)

    # ── Limah ───────────────────────────────────────────────────────────────
    def _wave(self, p, t, W, H, day):
        """a calm line of light near the foot that moves when she speaks, and
        her orb in the middle of it with songket diamonds turning round it"""
        voice = self._voice
        cx, y, half = W * .5, H - self._wave_y, min(W * .3, 280)
        amp = 2 + voice * 22
        breathe = .55 + .45 * math.sin(t * 1.2)
        factor = 1 if voice > .05 else breathe
        mode = (QPainter.CompositionMode.CompositionMode_Screen if day
                else QPainter.CompositionMode.CompositionMode_Plus)
        u = np.linspace(0, 1, self.WAVE_POINTS)
        xs = (cx - half + u * half * 2).tolist()
        env = np.sin(u * math.pi)
        p.save()
        p.setCompositionMode(mode)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for k, rgb, wdt, al in ((0, (79, 227, 208), 4.5, .2), (1, (79, 227, 208), 1.6, .9), (2, (240, 184, 74), 1.2, .8)):
            ys = (y + np.sin(u * (9 + k * 3) + t * (2.2 + k * .7) + k) * amp * env
                  * (.6 if k == 2 else 1) * factor).tolist()
            p.setPen(QPen(QColor(rgb[0], rgb[1], rgb[2], int(255 * al * (1 if day else .9))), wdt))
            p.drawPolyline(QPolygonF([QPointF(a, b) for a, b in zip(xs, ys)]))
        st = "speak" if voice > .05 and self._state == "idle" else self._state
        R = 15 + voice * 5
        orb = self._sprites["orb"]
        p.setOpacity(min(1.0, .45 + voice * .3))
        p.drawPixmap(QRectF(cx - R * 2.8, y - R * 2.8, R * 5.6, R * 5.6), orb, QRectF(orb.rect()))
        p.restore()
        p.setPen(QPen(QColor(79, 227, 208, 242), 1.4)); p.setBrush(QColor(4, 30, 36, 235))
        p.drawEllipse(QPointF(cx, y), R, R)
        spin = t * (2.2 if st == "think" else .35)
        p.setPen(_NOPEN)
        for k in range(8):
            a = spin + k / 8 * TAU
            dx, dy = cx + math.cos(a) * (R + 6), y + math.sin(a) * (R + 6)
            r = 1.7 * math.sqrt(2)                  # a 3.4 px square turned to a diamond
            b = a + math.pi / 4 + math.pi / 4
            p.setBrush(QColor(240, 184, 74, 115 if k % 2 else 242))
            p.drawPolygon(QPolygonF([QPointF(dx + math.cos(b + j * math.pi / 2) * r,
                                             dy + math.sin(b + j * math.pi / 2) * r) for j in range(4)]))
        d = (4.5 + voice * 3 + (math.sin(t * 6) * 1.3 if st == "listen" else 0)) * math.sqrt(2)
        p.setBrush(QColor("#f0b84a"))
        p.drawPolygon(QPolygonF([QPointF(cx, y - d), QPointF(cx + d, y), QPointF(cx, y + d), QPointF(cx - d, y)]))
        label = self._labels.get(st, self._labels["idle"])
        f = px_font(14, QFont.Weight.DemiBold)
        lx = cx - QFontMetricsF(f).horizontalAdvance(label) / 2
        p.setFont(f)
        p.setPen(QColor(0, 0, 0, 115)); p.drawText(QPointF(lx + 1, y - R - 15), label)
        p.setPen(QColor("#fff8ec") if day else QColor("#7ef0e0")); p.drawText(QPointF(lx, y - R - 16), label)
