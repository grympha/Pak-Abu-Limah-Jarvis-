"""gui/folder_holo.py — a folder as a floating 3D hologram over the centre of the window.

    FolderHolo.set_listing(path, entries, crumb)   tiles: two rows of six on a
                                                   curved wall that bends round
                                                   the viewer, gently bobbing
    FolderHolo.set_preview(path, preview)          one file, floating tilted
    pointer(x, y) / pinch() / swipe(dir) / pick(n)  hand gestures or voice
    mouse: hover lights a tile, click opens it      Back button (top left), right-click
                                                   or Backspace: one step back
                                                   Close button (top right): closed()

It only asks; the window does the work: want_folder(path) (".." = one up),
want_preview(path, page), want_open(path) and want_thumbs(paths) — small
pictures for the tiles on screen, handed back through set_thumb(path, thumb). Nothing here reads a folder,
opens a file in an app or changes a file. The whole widget is laid over the
centre and starts with a dark veil, so everything under it is dimmed.

Qt thread only. Colours from C (the KL screen: teal lines, amber for the tile
you point at), fonts from gui/style.
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import (QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath,
                         QPen, QPolygonF, QRadialGradient, QTransform)
from PyQt6.QtWidgets import QWidget

from core.folder_view import PAGE, page_of, pages
from gui.look import LOOK
from gui.style import px_font
from gui.theme import C

try:
    from PyQt6.QtMultimedia import QMediaPlayer, QVideoSink
    HAVE_VIDEO = True
except Exception:                       # a Qt without multimedia: videos show as a card
    HAVE_VIDEO = False

_LABEL = {"pdf": "PDF", "image": "IMG", "video": "▶", "audio": "♪", "text": "TXT",
          "office": "DOC", "program": "EXE", "other": "•"}


def _col(c, a: float = 1.0) -> QColor:
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, a)))
    return q


class FolderHolo(QWidget):
    want_folder = pyqtSignal(str)
    want_preview = pyqtSignal(str, int)
    want_open = pyqtSignal(str)
    want_thumbs = pyqtSignal(list)       # file paths on this page with no thumbnail yet
    closed = pyqtSignal()
    left_preview = pyqtSignal()           # back to the tiles: drop any preview in flight

    VEIL = 0.88          # how dark the veil over the rest of the window is

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setMouseTracking(True)          # hover lights the tile under the mouse
        self._back_hot = False
        self._close_hot = False
        self._thumbs: dict = {}              # path -> QImage, or str (the first words)
        self._thumb_asked: set = set()
        self._path, self._entries, self._crumb = "", [], ""
        self._page, self._hot, self._view = 0, -1, "tiles"
        self._note, self._note_at = "", 0.0
        self._ptr: QPointF | None = None       # where the hand points (target)
        self._ring: QPointF | None = None      # where the ring is drawn: glides to the target
        self._last_tick = time.monotonic()
        self._pinch_at = 0.0
        self._t0 = time.monotonic()
        self._rects: list[QRectF] = []
        self._pv_path, self._pv = "", None
        self._above = None                 # a sibling (the ask bar) the floor stays above
        self._pv_img: QImage | None = None
        self._text_off, self._text_screen = 0, 20
        self._frame: QImage | None = None
        self._player = self._sink = None
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._wheel = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)            # ~60 fps, so the ring glides between hand readings
        self._timer.timeout.connect(self._on_tick)

    # ── what the window tells it ─────────────────────────────────────────────
    def set_listing(self, path: str, entries: list, crumb: str) -> None:
        self._stop_video()
        self._path, self._entries, self._crumb = str(path), list(entries or []), str(crumb or "")
        self._page, self._hot, self._view = 0, -1, "tiles"
        self._pv_path, self._pv, self._pv_img = "", None, None
        self._thumb_asked = set()            # a new visit: try files without a thumbnail again
        self._layout()
        self._ask_thumbs()
        self.update()

    THUMB_CACHE = 400

    def set_thumb(self, path: str, thumb) -> None:
        try:
            kind, data = thumb
        except (TypeError, ValueError):
            return
        if kind == "image":
            img = QImage()
            if not isinstance(data, (bytes, bytearray)) or not img.loadFromData(bytes(data)) or img.isNull():
                return
            value = img
        elif kind == "text" and isinstance(data, str):
            value = data
        else:
            return
        self._thumbs[str(path)] = value
        while len(self._thumbs) > self.THUMB_CACHE:
            self._thumbs.pop(next(iter(self._thumbs)))
        self.update()

    def has_thumb(self, path: str) -> bool:
        return str(path) in self._thumbs

    def _ask_thumbs(self) -> None:
        want = [e.path for e in page_of(self._entries, self._page)
                if not e.is_dir and e.path not in self._thumbs and e.path not in self._thumb_asked]
        if want:
            if len(self._thumb_asked) > self.THUMB_CACHE * 2:
                self._thumb_asked = set()
            self._thumb_asked.update(want)
            self.want_thumbs.emit(want)

    def set_preview(self, path: str, preview) -> None:
        self._stop_video()
        self._pv_path, self._pv, self._view = str(path), preview, "preview"
        self._pv_img, self._text_off = None, 0
        self._note = ""
        kind = getattr(preview, "kind", "card")
        if kind == "pdf" and preview.png:
            img = QImage()
            img.loadFromData(preview.png)
            self._pv_img = None if img.isNull() else img
        elif kind == "image":
            r = QImageReader(str(path))
            r.setAutoTransform(True)
            s = r.size()
            if s.isValid() and s.width() > 1400:
                r.setScaledSize(s.scaled(1400, 1400, Qt.AspectRatioMode.KeepAspectRatio))
            img = r.read()
            self._pv_img = None if img.isNull() else img
        elif kind == "video":
            self._play(path)
        self.update()

    def set_note(self, text: str) -> None:
        self._note, self._note_at = str(text or ""), time.monotonic()
        self.update()

    # ── what the hand (or voice) does ────────────────────────────────────────
    RING_RATE = 18.0     # per second: how quickly the drawn ring catches up with the hand
    HOLD = 0.25          # share of a tile the pointer must be nearer another tile to move the highlight

    def pointer(self, x: float, y: float) -> None:
        self._ptr = QPointF(max(0.0, min(1.0, x)) * self.width(), max(0.0, min(1.0, y)) * self.height())
        if self._ring is None:
            self._ring = QPointF(self._ptr)
        if self._view == "tiles":
            self._hot = self._hit(self._ptr, keep=self._hot)
        self.update()

    def clear_pointer(self) -> None:
        """The hand is gone (gestures off): no ring left on screen."""
        self._ptr = self._ring = None
        self.update()

    def advance(self, dt: float) -> None:
        """Move the drawn ring toward the hand by `dt` seconds' worth."""
        if self._ptr is None or self._ring is None:
            return
        k = 1.0 - math.exp(-max(0.0, dt) * self.RING_RATE)
        self._ring = QPointF(self._ring.x() + (self._ptr.x() - self._ring.x()) * k,
                             self._ring.y() + (self._ptr.y() - self._ring.y()) * k)

    def ring_pos(self):
        return self._ring

    def _on_tick(self) -> None:
        now = time.monotonic()
        self.advance(min(0.1, now - self._last_tick))
        self._last_tick = now
        self.update()

    def wheelEvent(self, ev) -> None:
        self._wheel += ev.angleDelta().y()
        while abs(self._wheel) >= 120:
            way = "left" if self._wheel < 0 else "right"     # wheel down = next page
            self._wheel += 120 if self._wheel < 0 else -120
            self.swipe(way)
        ev.accept()

    # ── the mouse ────────────────────────────────────────────────────────────
    def back_rect(self) -> QRectF:
        return QRectF(16, 8, 104, 32)

    def close_rect(self) -> QRectF:
        return QRectF(max(140.0, self.width() - 120.0), 8, 104, 32)

    def back(self) -> None:
        """One step back: from a file to its folder, or out of this folder."""
        if self._view == "preview":
            self.swipe("down")
        else:
            self.want_folder.emit("..")

    def _tile_at(self, pos: QPointF) -> int:
        if not self._rects:
            self._layout()
        for i, r in enumerate(self._rects):
            if r.contains(pos):
                return i
        return -1

    def mouseMoveEvent(self, ev) -> None:
        pos = ev.position()
        self._back_hot = self.back_rect().contains(pos)
        self._close_hot = self.close_rect().contains(pos)
        over = -1
        if self._view == "tiles":
            over = self._tile_at(pos)
            self._hot = over
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._back_hot or self._close_hot or over >= 0
                       else Qt.CursorShape.ArrowCursor)
        self.update()

    def leaveEvent(self, ev) -> None:
        self._back_hot = self._close_hot = False
        if self._view == "tiles" and self._ptr is None:
            self._hot = -1
        self.update()
        super().leaveEvent(ev)

    def mousePressEvent(self, ev) -> None:
        pos = ev.position()
        if ev.button() == Qt.MouseButton.RightButton:
            self.back()
        elif ev.button() == Qt.MouseButton.LeftButton:
            if self.close_rect().contains(pos):
                self.closed.emit()
            elif self.back_rect().contains(pos):
                self.back()
            elif self._view == "tiles":
                i = self._tile_at(pos)
                if i >= 0:
                    self._hot = i
                    self.pinch()
        ev.accept()

    def keyPressEvent(self, ev) -> None:
        k = ev.key()
        if k == Qt.Key.Key_Backspace:
            self.back()
        elif k in (Qt.Key.Key_PageDown, Qt.Key.Key_Right):
            self.swipe("left")
        elif k in (Qt.Key.Key_PageUp, Qt.Key.Key_Left):
            self.swipe("right")
        else:
            super().keyPressEvent(ev)
            return
        ev.accept()

    def pinch(self) -> None:
        self._pinch_at = time.monotonic()
        if self._ptr is not None and self.close_rect().adjusted(-12, -8, 12, 8).contains(self._ptr):
            self.closed.emit()                  # the hand pinched the Close button
            return
        if self._ptr is not None and self.back_rect().adjusted(-12, -8, 12, 8).contains(self._ptr):
            self.back()                         # the hand pinched the Back button
            return
        if self._view == "preview":
            if self._pv_path:
                self.want_open.emit(self._pv_path)
            return
        items = page_of(self._entries, self._page)
        if 0 <= self._hot < len(items):
            e = items[self._hot]
            if e.is_dir:
                self.want_folder.emit(e.path)
            else:
                self.set_note(f"Opening {e.name}…")     # the preview loads on a worker
                self.want_preview.emit(e.path, 0)
        self.update()

    def pick(self, n: int) -> None:
        items = page_of(self._entries, self._page)
        if self._view != "tiles" or not (1 <= int(n) <= len(items)):
            return
        self._hot = int(n) - 1
        self.pinch()

    def swipe(self, way: str) -> None:
        way = str(way)
        if self._view == "preview":
            pv = self._pv
            if way == "down":
                self._stop_video()
                self._view, self._pv, self._pv_img = "tiles", None, None
                self._pv_path = ""
                self.left_preview.emit()
            elif pv is not None and pv.kind == "pdf":
                nxt = pv.page + (1 if way == "left" else -1)
                if 0 <= nxt < pv.pages:
                    self.want_preview.emit(self._pv_path, nxt)
            elif pv is not None and pv.kind == "text":
                lines = (pv.text or "").count("\n") + 1
                if way == "left" and self._text_off + self._text_screen < lines:
                    self._text_off += self._text_screen
                elif way == "right":
                    self._text_off = max(0, self._text_off - self._text_screen)
        else:
            if way == "left" and self._page < pages(self._entries) - 1:
                self._page, self._hot = self._page + 1, -1
            elif way == "right" and self._page > 0:
                self._page, self._hot = self._page - 1, -1
            elif way == "down":
                self.want_folder.emit("..")
            self._layout()
            self._ask_thumbs()
        self.update()

    def keep_above(self, widget) -> None:
        """Draw the floor, beam and footer above this sibling (the ask bar)."""
        self._above = widget
        self.update()

    def floor_y(self) -> float:
        H = float(self.height())
        w = self._above
        try:
            if w is not None and w.isVisible() and w.parentWidget() is self.parentWidget():
                return max(H * 0.6, min(H, w.y() - 6.0 - self.y()))
        except RuntimeError:               # the bar was deleted
            self._above = None
        return H

    def follow_parent(self) -> None:
        """Keep covering the parent widget whenever it is resized."""
        if self.parentWidget() is not None:
            self.parentWidget().installEventFilter(self)
            self.setGeometry(self.parentWidget().rect())

    def eventFilter(self, obj, ev):
        from PyQt6.QtCore import QEvent
        if obj is self.parentWidget() and ev.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
        return False

    # ── read back (window and tests) ─────────────────────────────────────────
    def view(self) -> str:
        return self._view

    def hot(self) -> int:
        return self._hot

    def page(self) -> int:
        return self._page

    def text_offset(self) -> int:
        return self._text_off

    def animating(self) -> bool:
        return self._timer.isActive()

    def tile_rect(self, i: int) -> QRectF:
        if not self._rects:
            self._layout()
        return self._rects[i] if 0 <= i < len(self._rects) else QRectF()

    # ── life ─────────────────────────────────────────────────────────────────
    def showEvent(self, ev):
        self._timer.start()
        super().showEvent(ev)

    def hideEvent(self, ev):
        self._timer.stop()
        self._stop_video()
        super().hideEvent(ev)

    def resizeEvent(self, ev):
        self._layout()
        super().resizeEvent(ev)

    # ── video, muted: it must never talk over the assistant or into the mic ──
    def _play(self, path) -> None:
        if not HAVE_VIDEO:
            return
        try:
            if self._player is None:
                self._player = QMediaPlayer(self)
                self._sink = QVideoSink(self)
                self._player.setVideoOutput(self._sink)
                self._sink.videoFrameChanged.connect(self._on_frame)
            self._player.setSource(QUrl.fromLocalFile(str(path)))
            self._player.play()
        except Exception as e:
            self.set_note(f"Can't play this video ({e}).")

    def _on_frame(self, frame) -> None:
        try:
            img = frame.toImage()
            if not img.isNull():
                self._frame = img
        except Exception:
            pass

    def _stop_video(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setSource(QUrl())
            except Exception:
                pass
        self._frame = None

    # ── geometry: a curved wall of tiles ─────────────────────────────────────
    def _tile(self) -> float:
        W, H = max(1, self.width()), max(1, self.height())
        # six columns across 80% of the width; the outer ones come ~13% nearer
        return max(48.0, min(124.0, W * 0.80 / 5 * 0.72, H * 0.24))

    def _wall(self):
        W, H = self.width(), self.height()
        return W / 2, H * 0.43, max(700.0, W * 0.85)     # centre x, centre y, radius = focal length

    def _tilt(self):
        if self._ptr is None or self.width() < 2:
            return 0.0, 0.0
        return ((self._ptr.x() / self.width()) - 0.5) * 2, ((self._ptr.y() / self.height()) - 0.5) * 2

    def _corners(self, i: int, lift: float = 0.0, bob: float = 0.0):
        """The four screen corners of tile i on this page."""
        cx0, cy0, R = self._wall()
        s = self._tile()
        row, k = divmod(i, 6)
        a_max = math.atan(0.40 * self.width() / R)          # outer columns at 10% / 90%
        a = (k - 2.5) / 2.5 * a_max
        tx, ty = self._tilt()
        yaw, pitch = math.radians(tx * 7), math.radians(-ty * 4 + 5)
        cy = (row - 0.5) * (s + 22) + bob
        cx, cz = R * math.sin(a), R * math.cos(a) - lift
        ux, uz = math.cos(a), -math.sin(a)                 # along the tile, tangent to the wall
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x = cx + sx * s / 2 * ux
            z = cz + sx * s / 2 * uz
            y = cy + sy * s / 2
            # turn the whole wall a little with the hand (parallax), about its centre
            z -= R
            x, z = x * math.cos(yaw) + z * math.sin(yaw), -x * math.sin(yaw) + z * math.cos(yaw)
            y, z = y * math.cos(pitch) - z * math.sin(pitch), y * math.sin(pitch) + z * math.cos(pitch)
            z += R
            z = max(80.0, z)
            pts.append(QPointF(cx0 + R * x / z, cy0 + R * y / z))
        return pts

    def _layout(self) -> None:
        n = len(page_of(self._entries, self._page))
        self._rects = [QPolygonF(self._corners(i)).boundingRect() for i in range(n)]

    def _hit(self, p: QPointF, keep: int = -1) -> int:
        """The tile under the pointer. The one already lit stays lit until the
        pointer is clearly nearer another, so it does not flicker at an edge."""
        if not self._rects:
            self._layout()
        reach = self._tile() * 0.95             # covers the gap between tiles: no dark spot to cross
        dist = [math.hypot(r.center().x() - p.x(), r.center().y() - p.y()) for r in self._rects]
        if not dist:
            return -1
        best = min(range(len(dist)), key=dist.__getitem__)
        if 0 <= keep < len(dist) and dist[keep] < reach * 1.15 \
                and dist[best] > dist[keep] - self._tile() * self.HOLD:
            return keep
        return best if dist[best] < reach else -1

    # ── painting ─────────────────────────────────────────────────────────────
    def paintEvent(self, _ev):
        # An exception escaping a Qt virtual aborts the whole app, so nothing may.
        p = QPainter(self)
        try:
            self._paint_all(p)
        except Exception as e:
            print(f"[FolderHolo] paint failed: {e}")
        finally:
            p.end()

    def _paint_all(self, p):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        t = time.monotonic() - self._t0
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), _col(C.BG, self.VEIL))
        self._paint_beam(p, W, self.floor_y())
        if self._view == "tiles":
            self._layout()
            self._paint_tiles(p, t)
        else:
            self._paint_preview(p, t)
        self._paint_scan(p, W, H)
        self._paint_text(p, W, self.floor_y())
        self._paint_ring(p)

    def _paint_beam(self, p, W, H):
        base = QPointF(W / 2, H - 26)
        top_w, top_y = min(W * 0.8, 900), H * 0.36
        beam = QPolygonF([QPointF(base.x() - 18, base.y()), QPointF(base.x() + 18, base.y()),
                          QPointF(W / 2 + top_w / 2, top_y), QPointF(W / 2 - top_w / 2, top_y)])
        g = QLinearGradient(0, base.y(), 0, top_y)
        g.setColorAt(0, _col(C.PRI, 0.28))
        g.setColorAt(0.7, _col(C.PRI, 0.05))
        g.setColorAt(1, _col(C.PRI, 0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPolygon(beam)
        fl = QRectF(W / 2 - min(W * 0.33, 380), H - 52, min(W * 0.66, 760), 52)
        rg = QRadialGradient(fl.center(), fl.width() / 2)
        rg.setColorAt(0, _col(C.PRI, 0.18))
        rg.setColorAt(1, _col(C.PRI, 0.0))
        p.setBrush(rg)
        p.setPen(QPen(_col(C.PRI, 0.45), 1))
        p.drawEllipse(fl)
        d = QPolygonF([QPointF(base.x(), base.y() - 11), QPointF(base.x() + 11, base.y()),
                       QPointF(base.x(), base.y() + 11), QPointF(base.x() - 11, base.y())])
        p.setPen(QPen(_col(C.ACC, 0.9), 1))
        p.setBrush(_col(C.ACC, 0.95))
        p.drawPolygon(d)

    def _paint_tiles(self, p, t):
        items = page_of(self._entries, self._page)
        if not items:
            p.setFont(px_font(16))
            p.setPen(_col(C.TEXT_DIM, 0.9))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "This folder is empty.")
            return
        motion = LOOK.motion
        s = self._tile()
        order = sorted(range(len(items)), key=lambda i: (i == self._hot, -abs((i % 6) - 2.5)))
        for i in order:
            e = items[i]
            hot = i == self._hot
            bob = math.sin(t * 1.5 + i * 0.9) * 6 * motion
            q = self._corners(i, lift=60.0 if hot else 0.0, bob=bob)
            # glow on the floor under the tile
            shadow = QRectF(q[3].x() + s * 0.1, q[3].y() + 26 - bob * 0.3, max(4.0, q[2].x() - q[3].x() - s * 0.2), 12)
            rg = QRadialGradient(shadow.center(), shadow.width() / 2)
            rg.setColorAt(0, _col(C.PRI, 0.30))
            rg.setColorAt(1, _col(C.PRI, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rg)
            p.drawEllipse(shadow)
            poly = QPolygonF(q)
            # the frame and the face, drawn flat on 100 x 100 then mapped onto the tile's quad
            tr = QTransform()
            if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(100, 0), QPointF(100, 100), QPointF(0, 100)]),
                                     poly, tr):
                p.save()
                p.setTransform(tr, True)
                self._paint_frame(p, i, hot)
                p.setClipPath(self.frame_path(i, self.INNER))
                self._paint_face(p, e, i, hot)
                p.restore()

    # ── the HUD frame of a tile: cut corners, an inner line, light bars, ticks ──
    OUTER, INNER = 2.0, 5.5
    # corner cuts (top-left, top-right, bottom-right, bottom-left), in tile units; tiles take turns
    _CUTS = ((0, 10, 14, 0),)                 # one design for every tile

    @classmethod
    def frame_path(cls, i: int, inset: float = 2.0) -> QPainterPath:
        tl, tr, br, bl = cls._CUTS[i % len(cls._CUTS)]
        a, b = inset, 100.0 - inset
        pts = [(a + tl, a), (b - tr, a), (b, a + tr), (b, b - br), (b - br, b), (a + bl, b), (a, b - bl), (a, a + tl)]
        path = QPainterPath()
        path.moveTo(*pts[0])
        for x, y in pts[1:]:
            path.lineTo(x, y)
        path.closeSubpath()
        return path

    def _paint_frame(self, p, i: int, hot: bool) -> None:
        line = C.ACC if hot else C.PRI
        g = QLinearGradient(0, 0, 100, 100)
        g.setColorAt(0, _col(line, 0.22 if hot else 0.16))
        g.setColorAt(0.55, _col(C.BG, 0.72))
        g.setColorAt(1, _col(line, 0.10))
        p.setBrush(g)
        p.setPen(QPen(_col(line, 0.95 if hot else 0.75), 1.6 if hot else 1.1))
        p.drawPath(self.frame_path(i, self.OUTER))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_col(line, 0.45 if hot else 0.32), 0.6))
        p.drawPath(self.frame_path(i, self.INNER))
        # light bars on the edge, and a strip of ticks: where depends on the tile's shape
        bar = QPen(_col(line, 1.0 if hot else 0.85), 2.6)
        bar.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(bar)
        tl, tr, br, bl = self._CUTS[i % len(self._CUTS)]
        p.drawLine(QPointF(4 + tl, 0.6), QPointF(34 + tl, 0.6))
        p.drawLine(QPointF(99.4, 56), QPointF(99.4, 82 - br))
        ticks = [QRectF(14 + k * 4.2, 97.2, 2.4, 2.2) for k in range(8)]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_col(line, 0.75 if hot else 0.55))
        for r in ticks:
            p.drawRect(r)

    # where things sit on a tile (100 x 100), all well inside the frame's inner line
    _R_NUM = QRectF(11, 12, 16, 9)
    _R_THUMB = QRectF(11, 12, 74, 44)
    _R_TAG = QRectF(63, 47, 22, 9)
    _R_ICON = QRectF(30, 16, 40, 40)
    _R_NAME = QRectF(11, 60, 78, 12)
    _R_DATE = QRectF(11, 73, 72, 10)

    @classmethod
    def content_rects(cls) -> dict:
        return {"number": cls._R_NUM, "thumb": cls._R_THUMB, "tag": cls._R_TAG, "icon": cls._R_ICON,
                "name": cls._R_NAME, "date": cls._R_DATE}

    def _paint_face(self, p, e, i, hot):
        line = C.ACC if hot else C.PRI
        th = None if e.is_dir else self._thumbs.get(e.path)
        if th is not None:
            self._paint_thumb(p, e, hot, th)
        else:
            self._paint_icon(p, e)
        # the tile number, on a small dark tab
        p.setFont(px_font(6.5, mono=True))
        p.fillRect(self._R_NUM, _col(C.BG, 0.85))
        p.setPen(_col(line, 1))
        p.drawText(self._R_NUM, Qt.AlignmentFlag.AlignCenter, str(i + 1))
        p.setFont(px_font(8.5))
        p.setPen(_col(C.WHITE if not hot else C.ACC, 1.0))
        r = self._R_NAME
        name = p.fontMetrics().elidedText(e.name, Qt.TextElideMode.ElideMiddle, int(r.width()))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, name)
        p.setFont(px_font(7))
        p.setPen(_col(C.TEXT_DIM, 0.95))
        try:
            when = time.strftime("%d %b", time.localtime(e.mtime)) if e.mtime else ""
        except (OSError, OverflowError, ValueError):   # pre-1970 or far-future dates on Windows
            when = ""
        p.drawText(self._R_DATE, Qt.AlignmentFlag.AlignCenter, when)

    def _paint_icon(self, p, e):
        """No picture: a folder or page outline in the middle."""
        kc = C.ACC if e.kind == "folder" else (C.TEXT_DIM if e.kind == "program" else C.PRI)
        p.setPen(QPen(_col(kc, 0.95), 2))
        p.setBrush(_col(kc, 0.12))
        path = QPainterPath()
        if e.kind == "folder":
            path.moveTo(33, 24); path.lineTo(46, 24); path.lineTo(50, 29); path.lineTo(67, 29)
            path.lineTo(67, 52); path.lineTo(33, 52); path.closeSubpath()
            p.drawPath(path)
        else:
            path.moveTo(38, 19); path.lineTo(56, 19); path.lineTo(63, 26); path.lineTo(63, 54)
            path.lineTo(38, 54); path.closeSubpath()
            p.drawPath(path)
            p.setFont(px_font(8, mono=True))
            p.drawText(QRectF(37, 33, 27, 14), Qt.AlignmentFlag.AlignCenter, _LABEL.get(e.kind, "•"))

    def _paint_thumb(self, p, e, hot, th):
        """The real picture: the photo, page 1, or the first lines, inside its own box."""
        line = C.ACC if hot else C.PRI
        box = self._R_THUMB
        p.save()
        p.setClipRect(box)
        if isinstance(th, str):
            p.fillRect(box, _col(C.BG, 0.9))
            p.setFont(px_font(5, mono=True))
            p.setPen(_col(C.TEXT, 0.85))
            y = box.top() + 11                         # below the tile number
            for ln in th.splitlines()[:5]:
                p.drawText(QRectF(box.left() + 3, y, box.width() - 6, 7), Qt.AlignmentFlag.AlignLeft, ln[:40])
                y += 6.5
        else:
            k = max(box.width() / max(1, th.width()), box.height() / max(1, th.height()))
            w, h = th.width() * k, th.height() * k
            top = box.top() if e.kind == "pdf" else box.center().y() - h / 2     # a page shows its top
            p.drawImage(QRectF(box.center().x() - w / 2, top, w, h), th)
            p.fillRect(box, _col(C.PRI, 0.10))                                 # a hologram tint
        p.restore()
        p.setPen(QPen(_col(line, 0.8), 0.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box)
        tag = _LABEL.get(e.kind, "")
        if tag and tag != "•":
            p.setFont(px_font(6.5, mono=True))
            p.fillRect(self._R_TAG, _col(C.BG, 0.85))
            p.setPen(_col(line, 1))
            p.drawText(self._R_TAG, Qt.AlignmentFlag.AlignCenter, tag)

    def _card_quad(self, w: float, h: float):
        """A floating card of w x h in the middle, turned a little toward the hand."""
        W, H = self.width(), self.height()
        tx, ty = self._tilt()
        yaw, pitch = math.radians(tx * 10 - 8), math.radians(-ty * 5 + 4)
        R = max(700.0, W * 0.85)
        cx0, cy0 = W / 2, H * 0.46
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x, y, z = sx * w / 2, sy * h / 2, 0.0
            x, z = x * math.cos(yaw) + z * math.sin(yaw), -x * math.sin(yaw) + z * math.cos(yaw)
            y, z = y * math.cos(pitch) - z * math.sin(pitch), y * math.sin(pitch) + z * math.cos(pitch)
            z += R
            pts.append(QPointF(cx0 + R * x / z, cy0 + R * y / z))
        return QPolygonF(pts)

    def _paint_preview(self, p, t):
        pv = self._pv
        W, H = self.width(), self.height()
        kind = getattr(pv, "kind", "card")
        img = self._frame if kind == "video" else self._pv_img
        maxw, maxh = W * 0.62, H * 0.72
        if img is not None and not img.isNull():
            k = min(maxw / img.width(), maxh / img.height())
            w, h = img.width() * k, img.height() * k
        elif kind == "text":
            w, h = min(maxw, 560), maxh
        else:
            w, h = min(maxw, 420), min(maxh, 240)
        bob = math.sin(t * 1.2) * 6 * LOOK.motion
        if kind == "pdf" and pv is not None and pv.pages > 1:          # next pages, faintly behind
            for n in (2, 1):
                q = self._card_quad(w, h)
                q.translate(n * 26, -n * 10 + bob)
                p.setPen(QPen(_col(C.PRI, 0.35 / n), 1))
                p.setBrush(_col(C.PRI, 0.05))
                p.drawPolygon(q)
        quad = self._card_quad(w, h)
        quad.translate(0, bob)
        p.setPen(QPen(_col(C.PRI, 0.9), 1.5))
        p.setBrush(_col(C.BG, 0.85) if kind in ("text", "card", "video") else Qt.BrushStyle.NoBrush)
        p.drawPolygon(quad)
        tr = QTransform()
        if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(w, 0), QPointF(w, h), QPointF(0, h)]), quad, tr):
            p.save()
            p.setTransform(tr, True)
            if img is not None and not img.isNull():
                p.drawImage(QRectF(0, 0, w, h), img)
                p.fillRect(QRectF(0, 0, w, h), _col(C.PRI, 0.06))
            elif kind == "text":
                self._paint_text_page(p, w, h, pv)
            else:
                p.setFont(px_font(18))
                p.setPen(_col(C.WHITE, 1))
                p.drawText(QRectF(10, h * 0.28, w - 20, 30), Qt.AlignmentFlag.AlignCenter,
                           getattr(pv, "title", "") or Path(self._pv_path).name)
                p.setFont(px_font(12))
                p.setPen(_col(C.TEXT_DIM, 1))
                hint = "Loading the video…" if kind == "video" else "Pinch again to open it in its app"
                p.drawText(QRectF(10, h * 0.28 + 40, w - 20, 22), Qt.AlignmentFlag.AlignCenter,
                           getattr(pv, "info", "") or "")
                p.drawText(QRectF(10, h * 0.28 + 66, w - 20, 22), Qt.AlignmentFlag.AlignCenter, hint)
            p.restore()
        cap = f"{getattr(pv, 'title', '')}  ·  {getattr(pv, 'info', '')}".strip(" ·")
        p.setFont(px_font(13))
        p.setPen(_col(C.PRI, 0.95))
        r = quad.boundingRect()
        p.drawText(QRectF(0, r.bottom() + 6, W, 20), Qt.AlignmentFlag.AlignHCenter, cap)

    def _paint_text_page(self, p, w, h, pv):
        f = px_font(12, mono=True)
        p.setFont(f)
        lh = max(12, p.fontMetrics().height())
        self._text_screen = max(1, int((h - 24) // lh))
        lines = (getattr(pv, "text", "") or "").splitlines()
        p.setPen(_col(C.TEXT, 1))
        y = 12
        for ln in lines[self._text_off:self._text_off + self._text_screen]:
            p.drawText(QRectF(14, y, w - 28, lh), Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(ln, Qt.TextElideMode.ElideRight, int(w - 28)))
            y += lh

    def _paint_scan(self, p, W, H):
        p.setPen(QPen(_col(C.PRI, 0.035), 1))
        for y in range(0, H, 4):
            p.drawLine(0, y, W, y)

    def _paint_text(self, p, W, H):
        p.setFont(px_font(14, mono=True))
        p.setPen(_col(C.PRI, 0.95))
        crumb = self._crumb if self._view == "tiles" else f"{self._crumb}  ›  {Path(self._pv_path).name}"
        p.drawText(QRectF(0, 10, W, 22), Qt.AlignmentFlag.AlignHCenter, crumb)
        p.setFont(px_font(11, spacing=1.5))
        p.setPen(_col(C.PRI, 0.85))
        if self._view == "tiles":
            foot = f"PAGE {self._page + 1} OF {pages(self._entries)}  ·  {len(self._entries)} ITEMS"
            legend = "✌ close  ·  ⇣ swipe or right-click: back\n⇆ swipe, wheel or ← →: page  ·  🤏 pinch or click: preview"
        else:
            pv = self._pv
            foot = (f"PAGE {pv.page + 1} OF {pv.pages}  ·  " if pv is not None and pv.kind == "pdf" else "") \
                + "PINCH AGAIN TO OPEN IN ITS APP"
            legend = "⇣ swipe or right-click: back to the folder\n⇆ swipe: turn page  ·  🤏 pinch: open in app"
        p.drawText(QRectF(0, H - 20, W, 18), Qt.AlignmentFlag.AlignHCenter, foot)
        p.setFont(px_font(11))
        p.setPen(_col(C.TEXT_DIM, 0.95))
        p.drawText(QRectF(14, H - 46, 360, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, legend)
        self._paint_back(p)
        if self._note and time.monotonic() - self._note_at < 4.0:
            p.setFont(px_font(13, mono=True))
            p.setPen(_col(C.ACC, 1))
            p.drawText(QRectF(0, H - 70, W, 20), Qt.AlignmentFlag.AlignHCenter, self._note)

    def _paint_back(self, p):
        self._paint_button(p, self.back_rect(), "‹  Back", self._back_hot)
        self._paint_button(p, self.close_rect(), "Close  ✕", self._close_hot)

    def _paint_button(self, p, r: QRectF, text: str, mouse_on: bool) -> None:
        hand = self._ptr is not None and r.adjusted(-12, -8, 12, 8).contains(self._ptr)
        lit = mouse_on or hand
        line = C.ACC if lit else C.PRI
        p.setPen(QPen(_col(line, 0.95 if lit else 0.7), 1.5))
        p.setBrush(_col(line, 0.18 if lit else 0.08))
        p.drawRoundedRect(r, 6, 6)
        p.setFont(px_font(13))
        p.setPen(_col(C.ACC if lit else C.WHITE, 1))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_ring(self, p):
        if self._ring is None:
            return
        k = 0.55 if time.monotonic() - self._pinch_at < 0.18 else 1.0
        r = 22 * k
        p.setPen(QPen(_col(C.ACC, 0.95), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(self._ring, r, r)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_col(C.ACC, 0.95))
        p.drawEllipse(self._ring, 5 * k, 5 * k)
