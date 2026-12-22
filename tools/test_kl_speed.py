"""The KL screen draws less per frame: the greeting is cached, the landmark
names are cached, solid panels are left out of the city's repaint, and the
voice wave uses fewer points (gui/kl_layout.py, gui/kl_scene.py).

    python tools/test_kl_speed.py
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtCore import QPoint, QRect
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

FMT = QImage.Format.Format_ARGB32_Premultiplied

def grab(w):
    img = QImage(w.size(), FMT); img.fill(0)
    p = QPainter(img); w.render(p); p.end()
    return img

# ── 1. the greeting is drawn once and reused ─────────────────────────────────
from gui.kl_layout import KLHello
from gui.theme import C
h = KLHello("Limah", "Aminah")
h.resize(900, 112); h.show(); app.processEvents()
a = grab(h); b = grab(h)
check("hello_built_once", h.builds == 1, h.builds)
check("hello_same_picture", a == b)
direct = QImage(h.size(), FMT); direct.fill(0)
p = QPainter(direct); h.paint_text(p)
check("hello_cache_matches_direct_paint", h._pix.toImage().convertToFormat(FMT) == direct)   # render() adds the window background
h.set_names("Pak Abu")
grab(h)
check("hello_rebuilt_on_new_name", h.builds == 2, h.builds)
old = C.TEXT
C.TEXT = "#123456"
grab(h)
C.TEXT = old
check("hello_rebuilt_on_new_colours", h.builds == 3, h.builds)
h.resize(700, 112); grab(h)
check("hello_rebuilt_on_resize", h.builds == 4, h.builds)
grab(h)
check("hello_not_rebuilt_without_change", h.builds == 4, h.builds)

# ── 2. the city: names cached, solid panels not repainted every frame ───────
from gui.kl_scene import KLScene
sc = KLScene()
sc.resize(1280, 720)
img = QImage(1280, 720, FMT)
def frame(t):
    q = QPainter(img); sc._render(q, 1280, 720, 1.0, t); q.end()
sc.set_tags({"emas": ("Emas", "3,682.40")})
frame(1.0); frame(1.1); frame(1.2)
check("names_built_once", sc.names_builds == 1, sc.names_builds)
sc.set_avoid([QRect(0, 0, 400, 300)])
frame(1.3)
check("names_rebuilt_when_cards_move", sc.names_builds == 2, sc.names_builds)
sc.set_mode("night"); frame(1.4)
check("names_rebuilt_for_night", sc.names_builds == 3, sc.names_builds)

sc.set_solid([QRect(900, 20, 360, 500)])
reg = sc.frame_region()
check("frame_skips_solid_panel", not reg.contains(QPoint(1000, 200)))
check("frame_keeps_open_city", reg.contains(QPoint(300, 600)) and reg.contains(QPoint(1270, 700)))
sc.set_solid([])
check("frame_whole_without_panels", sc.frame_region().contains(QPoint(1000, 200)))

# ── 3. a lighter voice wave ──────────────────────────────────────────────────
check("wave_fewer_points", KLScene.WAVE_POINTS <= 64, KLScene.WAVE_POINTS)

# ── the real window hands the solid panels to the city ──────────────────────
from memory import config_manager as CM
CM.update_config = lambda **kw: None
from gui.look import LOOK
LOOK["panels"] = "kl"
from gui.window import MainWindow
win = MainWindow(""); win.resize(1400, 860); win.show(); app.processEvents()
if hasattr(win, "_kl_overlay"):
    ov = win._kl_overlay
    solid = win._kl_scene._solid
    check("window_marks_chat_solid", any(r == ov.chat.geometry() for r in solid), (solid, ov.chat.geometry()))
    check("window_marks_today_solid", any(r == ov.today.geometry() for r in solid), solid)
else:
    check("kl_overlay_present", False)
win.close()

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
