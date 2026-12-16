"""gui/emblem3d.py - PAK ABU: the centre Keris / Pendekar, drawn in 3D and alive.

The flat emblems in gui/emblems.py come in three parts (backdrop, object, gem).
Here the backdrop is painted as before, and the object gets:

    depth       stacked dark copies behind it (its metal / carved side) and a
                gold rim between side and face
    shadow      a soft shadow cast on the moon behind it
    light       the face lit from one side; for the keris the light follows
                its turn
    glint       a bright band that sweeps across now and then - more often
                while the assistant speaks
    motion      keris: turns slowly side to side and floats; pendekar: breathes
                and sways in his stance. Scaled by Rupa -> MOTION (STILL = none).

Speed: the object is drawn ONCE per size / colour scheme into an image and
reused; a frame only moves and tints copies of it. Qt thread only. Colours
come from C (the dark side is C.PRI_DIM darkened).
"""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QImage, QLinearGradient, QPainter, QPen)

from gui.theme import C

_FMT = QImage.Format.Format_ARGB32_Premultiplied
_CACHE: dict = {}
RENDERS = 0           # object images built (tests check it is reused)
_T0 = time.monotonic()


# ── cached images of the object ──────────────────────────────────────────────
def _tinted(img: QImage, color: QColor) -> QImage:
    out = QImage(img.size(), _FMT)
    out.setDevicePixelRatio(img.devicePixelRatio())
    out.fill(0)
    p = QPainter(out)
    p.drawImage(0, 0, img)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), color)
    p.end()
    return out


def _blurred(img: QImage, k: int = 10) -> QImage:
    w, h = img.width(), img.height()
    small = img.scaled(max(1, w // k), max(1, h // k), Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    out = small.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio,
                       Qt.TransformationMode.SmoothTransformation)
    out.setDevicePixelRatio(img.devicePixelRatio())
    return out


def _images(kind: str, r: float, dpr: float) -> dict:
    """The object alone (face), its dark side, its rim and its shadow."""
    global RENDERS
    from gui.emblems import PARTS
    key = (kind, int(round(r)), round(dpr, 2), C.PRI, C.PRI_DIM, C.BG)
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    if len(_CACHE) > 8:
        _CACHE.clear()
    side = r * 2.4                                     # object space is +-150 units = +-r
    px = max(8, int(math.ceil(side * dpr)))
    face = QImage(px, px, _FMT)
    face.setDevicePixelRatio(dpr)
    face.fill(0)
    p = QPainter(face)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(side / 2, side / 2)
    p.scale(r / 150.0, r / 150.0)
    PARTS[kind]["obj"](p, 0.3)
    p.end()
    RENDERS += 1
    shade = QColor(C.PRI_DIM).darker(260)
    black = QColor(0, 0, 0, 150)
    hit = {"side": side, "face": face, "dark": _tinted(face, shade),
           "rim": _tinted(face, QColor(C.PRI_DIM)), "shadow": _blurred(_tinted(face, black))}
    _CACHE[key] = hit
    return hit


# ── motion ───────────────────────────────────────────────────────────────────
def _pose(kind: str, t: float) -> dict:
    """Where the object is at time t (seconds of animation)."""
    if kind == "keris":
        th = 0.8 * math.sin(2 * math.pi * t / 6.0)          # turns, like held to the light
        return {"xs": max(0.22, math.cos(th)), "ys": 1.0,
                "rot": 2.0 * math.sin(2 * math.pi * t / 6.0),
                "dy": -3.0 * math.sin(2 * math.pi * t / 3.0),
                "depth": (-math.sin(th) * 16 + 3, 4.0), "light": -math.sin(th)}
    b = math.sin(2 * math.pi * t / 4.0)                      # breathing
    sway = math.sin(2 * math.pi * t / 4.0 + 0.6)
    return {"xs": 1.0 + 0.01 * b, "ys": 1.0 + 0.03 * b, "rot": 2.2 * sway, "dy": -2.0 * b,
            "depth": (5 + 3 * sway, 6.0), "light": -0.8}


def _place(p: QPainter, cx: float, cy: float, pose: dict, u: float, ox=0.0, oy=0.0) -> None:
    """Painter transform for the object image (top-left origin), offset in units."""
    p.translate(cx + ox * u, cy + (pose["dy"] + oy) * u)
    p.rotate(pose["rot"])
    p.scale(pose["xs"], pose["ys"])


# ── the frame ────────────────────────────────────────────────────────────────
def paint(kind: str, p: QPainter, cx: float, cy: float, r: float,
          amp: float = 0.0, live: bool = False, now: float | None = None) -> None:
    from gui.emblems import PARTS, _amp, _ok
    from gui.look import LOOK
    if not _ok(r) or r > 2000:
        return
    amp = _amp(amp)
    speed = LOOK.motion
    t = ((time.monotonic() - _T0) if now is None else now) * speed
    u = r / 150.0
    pose = _pose(kind, t)
    dpr = 1.0
    try:
        dev = p.device()
        dpr = float(dev.devicePixelRatioF()) if dev is not None else 1.0
    except Exception:
        pass
    im = _images(kind, r, dpr)
    side = im["side"]
    half = side / 2

    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    # 1. the backdrop, as before (+ a bevelled rim on the pendekar's moon)
    p.save()
    p.translate(cx, cy)
    p.scale(u, u)
    PARTS[kind]["back"](p, amp, live)
    if kind == "pendekar":
        bev = QLinearGradient(-112, -112, 112, 112)
        bev.setColorAt(0.0, QColor(255, 255, 255, 110))
        bev.setColorAt(1.0, QColor(C.PRI_DIM).darker(220))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QBrush(bev), 6))
        p.drawEllipse(QPointF(0, 0), 108, 108)
    p.restore()

    dx, dy = pose["depth"]

    # 2. its shadow on the backdrop
    p.save()
    _place(p, cx, cy, pose, u, dx * 1.6 + 6, 12)
    p.drawImage(QPointF(-half, -half), im["shadow"])
    p.restore()

    # 3. depth: the dark side, then the gold rim
    steps = 8
    for i in range(steps, 0, -1):
        k = i / steps
        p.save()
        _place(p, cx, cy, pose, u, dx * k, dy * k)
        p.drawImage(QPointF(-half, -half), im["dark"])
        p.restore()
    p.save()
    _place(p, cx, cy, pose, u, dx * 0.1, dy * 0.1)
    p.drawImage(QPointF(-half, -half), im["rim"])
    p.restore()

    # 4. the face, lit, with the glint
    lit = QImage(im["face"])
    q = QPainter(lit)
    q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceAtop)
    L = pose["light"]
    light = QLinearGradient(side * (0.5 + 0.5 * L), 0, side * (0.5 - 0.5 * L), side)
    light.setColorAt(0.0, QColor(255, 255, 255, 80))
    light.setColorAt(0.5, QColor(255, 255, 255, 0))
    light.setColorAt(1.0, QColor(0, 0, 0, 100))
    whole = QRectF(0, 0, side, side)
    q.fillRect(whole, QBrush(light))
    period = 1.6 if amp > 0.05 else 4.0                 # glints more while speaking
    g = (t / period) % 1.0 if speed > 0 else 0.0
    x = -side * 0.6 + g * side * 2.2
    band = QLinearGradient(x, 0, x + side * 0.3, side * 0.3)
    band.setColorAt(0.0, QColor(255, 255, 255, 0))
    band.setColorAt(0.5, QColor(255, 250, 225, int(140 + 80 * amp)))
    band.setColorAt(1.0, QColor(255, 255, 255, 0))
    q.fillRect(whole, QBrush(band))
    q.end()
    p.save()
    _place(p, cx, cy, pose, u)
    p.drawImage(QPointF(-half, -half), lit)
    # 5. the gem, moving with the object, glowing with the voice
    p.scale(u, u)
    PARTS[kind]["gem"](p, amp, live)
    p.restore()

    p.restore()


def keris_3d(p, cx, cy, r, amp=0.0, live=False):
    paint("keris", p, cx, cy, r, amp, live)


def pendekar_3d(p, cx, cy, r, amp=0.0, live=False):
    paint("pendekar", p, cx, cy, r, amp, live)
