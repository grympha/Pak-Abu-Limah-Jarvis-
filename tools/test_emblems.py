"""gui/emblems.py: Keris and Pendekar emblems, the carved arch.

    python tools/test_emblems.py
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtGui import QGuiApplication, QImage, QPainter, QColor
from PyQt6.QtCore import QRectF
app = QGuiApplication.instance() or QGuiApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

try:
    from gui import emblems as E
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

BG = QColor("#1d1008")
def draw(fn, w=400, h=400, **kw):
    img = QImage(w, h, QImage.Format.Format_ARGB32); img.fill(BG)
    p = QPainter(img); fn(p, **kw); p.end(); return img

def count(img):
    return sum(1 for y in range(0, img.height(), 3) for x in range(0, img.width(), 3) if img.pixelColor(x, y) != BG)

for name in ("keris", "pendekar"):
    fn = E.EMBLEMS.get(name)
    check(f"{name}_registered", callable(fn))
    if not callable(fn): continue
    quiet = draw(fn, cx=200, cy=200, r=150, amp=0.0, live=False)
    loud = draw(fn, cx=200, cy=200, r=150, amp=1.0, live=True)
    check(f"{name}_draws", count(quiet) > 500, count(quiet))
    check(f"{name}_reacts_to_voice", quiet != loud)
    ok = True
    try:
        for (w, h, r, a) in ((1, 1, 0.0, 0.0), (3000, 2000, 900.0, 1.0), (50, 50, -4.0, 2.0), (200, 200, float("nan"), 0.5)):
            draw(fn, w, h, cx=w / 2, cy=h / 2, r=r, amp=a, live=True)
    except Exception as e:
        ok = False; err = e
    check(f"{name}_any_size", ok, locals().get("err"))

arch = draw(lambda p: E.paint_arch(p, QRectF(40, 40, 320, 340)))
check("arch_draws", count(arch) > 100, count(arch))
try:
    draw(lambda p: E.paint_arch(p, QRectF(0, 0, 0, 0))); ok = True
except Exception as e:
    ok = False
check("arch_empty_rect_ok", ok)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
