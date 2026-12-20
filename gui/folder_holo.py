"""gui/folder_holo.py — a folder as a floating 3D hologram over the centre of the window.

    FolderHolo.set_listing(path, entries, crumb)   tiles: two rows of six on a
                                                   curved wall that bends round
                                                   the viewer, gently bobbing
    FolderHolo.set_preview(path, preview)          one file, floating tilted
    pointer(x, y) / pinch() / swipe(dir) / pick(n)  hand gestures or voice

It only asks; the window does the work: want_folder(path) (".." = one up),
want_preview(path, page) and want_open(path). Nothing here reads a folder,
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
    closed = pyqtSignal()
    left_preview = pyqtSignal()           # back to the tiles: drop any preview in flight

    VEIL = 0.88          # how dark the veil over the rest of the window is

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        self.setMouseTracking(False)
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
        self._layout()
        self.update()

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

    def keyPressEvent(self, ev) -> None:
        k = ev.key()
        if k in (Qt.Key.Key_PageDown, Qt.Key.Key_Right):
            self.swipe("left")
        elif k in (Qt.Key.Key_PageUp, Qt.Key.Key_Left):
            self.swipe("right")
        else:
            super().keyPressEvent(ev)
            return
        ev.accept()

    def pinch(self) -> None:
        self._pinch_at = time.monotonic()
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
            line = C.ACC if hot else C.PRI
            poly = QPolygonF(q)
            g = QLinearGradient(q[0], q[2])
            g.setColorAt(0, _col(line, 0.24 if hot else 0.20))
            g.setColorAt(0.55, _col(C.BG, 0.55))
            g.setColorAt(1, _col(line, 0.10))
            p.setBrush(g)
            p.setPen(QPen(_col(line, 0.95 if hot else 0.65), 2 if hot else 1.2))
            p.drawPolygon(poly)
            # the tile's face, drawn flat then mapped onto its quad
            tr = QTransform()
            if QTransform.quadToQuad(QPolygonF([QPointF(0, 0), QPointF(100, 0), QPointF(100, 100), QPointF(0, 100)]),
                                     poly, tr):
                p.save()
                p.setTransform(tr, True)
                self._paint_face(p, e, i, hot)
                p.restore()

    def _paint_face(self, p, e, i, hot):
        line = C.ACC if hot else C.PRI
        p.setFont(px_font(8, mono=True))
        p.setPen(_col(line, 0.8))
        p.drawText(QRectF(6, 3, 30, 12), Qt.AlignmentFlag.AlignLeft, str(i + 1))
        kc = C.ACC if e.kind == "folder" else (C.TEXT_DIM if e.kind == "program" else C.PRI)
        p.setPen(QPen(_col(kc, 0.95), 2))
        p.setBrush(_col(kc, 0.12))
        if e.kind == "folder":
            path = QPainterPath()
            path.moveTo(32, 26); path.lineTo(46, 26); path.lineTo(50, 31); path.lineTo(68, 31)
            path.lineTo(68, 55); path.lineTo(32, 55); path.closeSubpath()
            p.drawPath(path)
        else:
            path = QPainterPath()
            path.moveTo(37, 20); path.lineTo(57, 20); path.lineTo(64, 27); path.lineTo(64, 57)
            path.lineTo(37, 57); path.closeSubpath()
            p.drawPath(path)
            p.setFont(px_font(8, mono=True))
            p.drawText(QRectF(36, 36, 29, 14), Qt.AlignmentFlag.AlignCenter, _LABEL.get(e.kind, "•"))
        p.setFont(px_font(9))
        p.setPen(_col(C.WHITE if not hot else C.ACC, 1.0))
        name = p.fontMetrics().elidedText(e.name, Qt.TextElideMode.ElideMiddle, 92)
        p.drawText(QRectF(4, 62, 92, 14), Qt.AlignmentFlag.AlignCenter, name)
        p.setFont(px_font(7.5))
        p.setPen(_col(C.TEXT_DIM, 0.95))
        try:
            when = time.strftime("%d %b", time.localtime(e.mtime)) if e.mtime else ""
        except (OSError, OverflowError, ValueError):   # pre-1970 or far-future dates on Windows
            when = ""
        p.drawText(QRectF(4, 77, 92, 12), Qt.AlignmentFlag.AlignCenter, when)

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
            legend = "✌ close  ·  ⇣ swipe: up a folder\n⇆ swipe, wheel or ← →: page  ·  🤏 pinch: preview"
        else:
            pv = self._pv
            foot = (f"PAGE {pv.page + 1} OF {pv.pages}  ·  " if pv is not None and pv.kind == "pdf" else "") \
                + "PINCH AGAIN TO OPEN IN ITS APP"
            legend = "⇣ swipe: back to the folder\n⇆ swipe: turn page  ·  🤏 pinch: open in app"
        p.drawText(QRectF(0, H - 20, W, 18), Qt.AlignmentFlag.AlignHCenter, foot)
        p.setFont(px_font(11))
        p.setPen(_col(C.TEXT_DIM, 0.95))
        p.drawText(QRectF(14, H - 46, 360, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, legend)
        if self._note and time.monotonic() - self._note_at < 4.0:
            p.setFont(px_font(13, mono=True))
            p.setPen(_col(C.ACC, 1))
            p.drawText(QRectF(0, H - 70, W, 20), Qt.AlignmentFlag.AlignHCenter, self._note)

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
