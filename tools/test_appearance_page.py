"""The Appearance page (Look tab) offers only what the KL screen uses: no
Centre, Colour, Panels, Background, Effects, Glow, Panel Glass or Panels Shown.
Reset leaves the emblem and colour alone.

    python tools/test_appearance_page.py

Changes no settings: config writes are replaced.
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication, QLabel
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from memory import config_manager as CM
for fn in ("update_config", "save_ui_look", "save_hud_style", "_save_flag", "save_plugin_config"):
    if hasattr(CM, fn):
        setattr(CM, fn, lambda *a, **k: None)
from gui import look as L
L.save_ui_look = lambda *a, **k: None

ov = L.AppearanceOverlay("keris", "#4fe3d0")
labels = {w.text().strip().upper() for w in ov.findChildren(QLabel)}

for gone in ("CENTRE", "COLOUR", "PANELS", "BACKGROUND",
             "EFFECTS", "GLOW", "PANEL GLASS", "PANELS SHOWN"):
    check(f"no_{gone.lower().replace(' ', '_')}_row", gone not in labels, sorted(labels))
check("no_colour_swatches", not ov.findChildren(L._Swatch))
from PyQt6.QtWidgets import QSlider
check("no_sliders", not ov.findChildren(QSlider))
for kept in ("MOTION",):
    check(f"keeps_{kept.lower().replace(' ', '_')}", kept in labels, sorted(labels))

# Reset must not change the emblem or the colour any more.
got = []
ov.centre_picked.connect(lambda v: got.append(("centre", v)))
ov.accent_picked.connect(lambda v: got.append(("accent", v)))
saved = dict(L.LOOK)
ov._reset()
L.LOOK.clear(); L.LOOK.update(saved)
check("reset_keeps_centre_and_colour", got == [], got)

print("\nALL PASS" if not fails else f"\n{fails} FAILED")
sys.exit(1 if fails else 0)
