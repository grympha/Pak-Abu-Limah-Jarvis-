"""3D animated Keris / Pendekar (gui/emblem3d.py).

    python tools/test_emblem3d.py
"""
import math, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from gui import emblems as E
from gui.look import LOOK
try:
    from gui import emblem3d as D
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

S = 320
FMT = QImage.Format.Format_ARGB32_Premultiplied
def render(fn):
    img = QImage(S, S, FMT); img.fill(QColor("#03061c"))
    p = QPainter(img); fn(p); p.end()
    return img
def same(a, b): return a == b

# 1. the split draws exactly what the old one-piece emblem drew
for kind in ("keris", "pendekar"):
    old = render(lambda p: E.FLAT[kind](p, S/2, S/2, 130, 0.4, True))
    def parts(p, kind=kind):
        p.save(); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(S/2, S/2); p.scale(130/150, 130/150)
        E.PARTS[kind]["back"](p, 0.4, True)
        E.PARTS[kind]["obj"](p, 0.4)
        E.PARTS[kind]["gem"](p, 0.4, True)
        p.restore()
    check(f"{kind}_split_identical", same(old, render(parts)))

# 2. the centre uses the 3D versions; the small picker icons keep the flat ones
check("emblems_are_3d", E.EMBLEMS["keris"] is not E.FLAT["keris"]
      and set(E.EMBLEMS) == {"keris", "pendekar"})

# 3. animated over time, still when MOTION is off
for kind in ("keris", "pendekar"):
    a = render(lambda p: D.paint(kind, p, S/2, S/2, 130, 0.1, True, now=0.0))
    b = render(lambda p: D.paint(kind, p, S/2, S/2, 130, 0.1, True, now=1.7))
    check(f"{kind}_moves", not same(a, b))
    flat = render(lambda p: E.FLAT[kind](p, S/2, S/2, 130, 0.1, True))
    check(f"{kind}_looks_different_from_flat", not same(a, flat))
saved = LOOK.get("motion", "full")
LOOK["motion"] = "off"
a = render(lambda p: D.paint("keris", p, S/2, S/2, 130, 0.1, True, now=0.0))
b = render(lambda p: D.paint("keris", p, S/2, S/2, 130, 0.1, True, now=1.7))
check("motion_off_is_still", same(a, b))
LOOK["motion"] = saved

# 4. fast: the object is drawn once and reused; a frame stays cheap
D._CACHE.clear(); D.RENDERS = 0
img = QImage(S, S, FMT)
t0 = time.perf_counter()
for i in range(40):
    img.fill(0); p = QPainter(img)
    D.paint("pendekar", p, S/2, S/2, 130, 0.3 * (i % 3), True, now=i / 30)
    p.end()
ms = (time.perf_counter() - t0) / 40 * 1000
check("object_cached", D.RENDERS == 1, D.RENDERS)
check("frame_under_10ms", ms < 10, f"{ms:.1f} ms")

# 5. never raises on odd sizes
try:
    for r in (0, -5, float("nan"), 2, 4000):
        img.fill(0); p = QPainter(img); D.paint("keris", p, 10, 10, r, 0.0, False, now=0.0); p.end()
    check("odd_sizes_safe", True)
except Exception as e:
    check("odd_sizes_safe", False, e)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
