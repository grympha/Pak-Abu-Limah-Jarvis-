"""Pak Abu's Jalur Gemilang palette (gui/theme.py).

    python tools/test_malaysia_look.py
"""
import colorsys
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from gui import theme as T   # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))


def hsv(h):
    return colorsys.rgb_to_hsv(*rgb(h))


C = T.C
check("gold_is_main", C.PRI.lower() == "#ffcc00", C.PRI)
check("default_ui_color_is_gold", T.DEFAULT_UI_COLOR.lower() == "#ffcc00", T.DEFAULT_UI_COLOR)
r, g, b = rgb(C.BG)
check("night_navy_background", b > r and b > g and hsv(C.BG)[2] < 0.15, C.BG)
h, s, v = hsv(C.ACC)
check("speaking_is_jalur_red", (h < 0.04 or h > 0.95) and s > 0.7 and v > 0.7, C.ACC)
h, s, v = hsv(C.RED)
check("alert_is_red", (h < 0.04 or h > 0.95) and s > 0.6, C.RED)
h, s, v = hsv(C.GREEN)
check("listening_is_teal", 0.42 < h < 0.52 and s > 0.6, C.GREEN)
h, s, v = hsv(C.TEXT)
check("text_is_warm_light", 0.10 < h < 0.17 and v > 0.85, C.TEXT)

before = T.current_palette()
check("accent_change_still_works: other accent", T.apply_ui_accent("#00d4ff") and C.PRI.lower() != "#ffcc00", C.PRI)
check("accent_change_still_works: back to gold", T.apply_ui_accent(T.DEFAULT_UI_COLOR) and T.current_palette() == before,
      T.current_palette())

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
