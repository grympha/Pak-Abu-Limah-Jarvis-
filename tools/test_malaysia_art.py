"""Songket pattern and bunga raya ring (gui/malaysia_art.py).

    python tools/test_malaysia_art.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from PyQt6.QtGui import QGuiApplication, QImage, QPainter, QColor   # noqa: E402
app = QGuiApplication.instance() or QGuiApplication(sys.argv)

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


try:
    from gui import malaysia_art as A
except Exception as e:                       # the module does not exist yet
    check("module_imports", False, repr(e))
    print(f"\n{fails} FAILED"); sys.exit(1)

from gui.theme import C   # noqa: E402

NAVY = QColor(C.BG)


def canvas(w=400, h=300):
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(NAVY)
    return img


def changed(img):
    """Largest per-channel difference from the navy fill, and how many pixels differ."""
    worst, n = 0, 0
    for y in range(0, img.height(), 2):
        for x in range(0, img.width(), 2):
            c = img.pixelColor(x, y)
            d = max(abs(c.red() - NAVY.red()), abs(c.green() - NAVY.green()), abs(c.blue() - NAVY.blue()))
            if d:
                n += 1
                worst = max(worst, d)
    return worst, n


img = canvas()
p = QPainter(img); A.paint_songket(p, img.width(), img.height()); p.end()
worst, n = changed(img)
check("songket_draws_pixels", n > 50, n)
check("pattern_is_faint", worst <= int(0.08 * 255) + 2, worst)

img = canvas()
p = QPainter(img); A.paint_bunga_raya_ring(p, 200, 150, 100, 0.0); p.end()
worst, n = changed(img)
check("ring_draws_pixels", n > 50, n)

img2 = canvas()
p = QPainter(img2); A.paint_bunga_raya_ring(p, 200, 150, 100, 3.0); p.end()
check("ring_turns_with_phase", img2 != img)

ok = True
try:
    for (w, h, r) in ((1, 1, 0.0), (4000, 3000, 900.0), (50, 50, -5.0)):
        im = canvas(w, h)
        p = QPainter(im)
        A.paint_songket(p, w, h)
        A.paint_bunga_raya_ring(p, w / 2, h / 2, r, 1.0)
        p.end()
except Exception as e:
    ok = False; err = repr(e)
check("paints_at_any_size", ok, locals().get("err", ""))

from memory import config_manager as CM   # noqa: E402
check("songket_is_a_backdrop_choice", "songket" in CM._UI_LOOK_CHOICES["backdrop"], CM._UI_LOOK_CHOICES["backdrop"])
check("songket_is_default_backdrop", CM.UI_LOOK_DEFAULTS["backdrop"] == "songket", CM.UI_LOOK_DEFAULTS["backdrop"])
from gui import look as L   # noqa: E402
L.LOOK["backdrop"] = "plain"            # in memory only; never saved by the test
plain = L._render_ground(300, 200, 1.0, [], None).toImage()
L.LOOK["backdrop"] = "songket"
song = L._render_ground(300, 200, 1.0, [], None).toImage()
diff = sum(1 for y in range(0, 200, 2) for x in range(0, 300, 2) if plain.pixelColor(x, y) != song.pixelColor(x, y))
check("window_ground_paints_songket", diff > 50, diff)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
