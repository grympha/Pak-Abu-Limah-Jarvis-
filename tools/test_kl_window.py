"""MainWindow in the KL layout: the EN/BM switch is on screen and works, the
Setup and Controls drawers open beside the Today card (not over the
greeting), and the memory list is not left on the system's white.

    python tools/test_kl_window.py

Changes no settings: config writes, the prayer fetch and the KL feed are replaced.
"""
import os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication, QScrollArea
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
from plugins import malaysia as PM
PM._fetch_day = lambda zone: None
from gui import rumah_theme as RT
from gui.look import LOOK
LOOK["panels"] = "kl"
from gui import window as Wm
Wm.MainWindow._kl_fetch = lambda self: None
from gui.rumah import lang

def pump(n=20):
    for _ in range(n):
        app.processEvents(); time.sleep(0.01)

win = Wm.MainWindow("")
win.resize(1280, 860); win.show(); pump()
cw = win.centralWidget()
def on_cw(w):
    return w.geometry().translated(w.parentWidget().mapTo(cw, w.geometry().topLeft()) - w.geometry().topLeft())

check("lang_switch_shown", win._kl_lang.isVisible())
check("lang_switch_below_dock", win._kl_lang.geometry().top() > win._stairs.geometry().bottom())
start = lang()
other = "ms" if start == "en" else "en"
before = win._kl_chips.texts()
win._kl_lang._btns[other].click(); pump()
check("lang_switch_changes_language", lang() == other, lang())
check("lang_switch_retranslates_chips", win._kl_chips.texts() != before, win._kl_chips.texts())
win._kl_lang._btns[start].click(); pump()
check("lang_switch_back", lang() == start)

hello = on_cw(win._kl_hello)
for key in ("setup", "controls"):
    dict(win._stairs._buttons)[key].click(); pump()
    d = win._quick_drawer if key == "setup" else win._ctrl_drawer
    g = d.geometry()
    check(f"{key}_drawer_open", d.isVisible())
    check(f"{key}_drawer_clear_of_today", not g.intersects(on_cw(win._kl_today)), (g, on_cw(win._kl_today)))
    check(f"{key}_drawer_inside_window", cw.rect().contains(g), g)
    win._close_setup(); win._close_controls(); pump()

win._open_memory_panel(); pump()
ov = win._memory_overlay
areas = ov.findChildren(QScrollArea)
if areas:
    img = areas[0].viewport().grab().toImage()
    c = img.pixelColor(img.width() // 2, img.height() - 3)
    check("memory_list_not_white", c.lightness() < 120, c.name())
else:
    check("memory_list_not_white", True)    # no stored facts: no list to colour
ov.hide()

from PyQt6.QtWidgets import QLabel
name = win._assistant_name
title = [l.text() for l in ov.findChildren(QLabel) if "REMEMBERS" in l.text()]
check("memory_title_uses_assistant_name", title and title[0].endswith(f"WHAT {name.upper()} REMEMBERS"), title)
from gui.style import ai_name
check("ai_name_reads_window", ai_name(win._kl_today) == name, (ai_name(win._kl_today), name))

# ── a short city (news panel open, as in the user's screenshot) ─────────────
# The left column (Today, the buttons, EN/BM) and the chips + ask bar must
# not cover each other, and everything stays inside the city.
from PyQt6.QtCore import QRect, QPoint
win._show_content("NEWS — top world news today", "\n".join(f"{i}. headline" for i in range(40)))
sc = win._kl_scene
def in_scene(w):
    return QRect(w.mapTo(sc, QPoint(0, 0)), w.size())
for wh in (780, 700):                       # city about 545 px, then shorter still
    win.resize(1180, wh); pump(30)
    tag = f"short{sc.height()}"
    check(f"{tag}_scene_is_short", sc.height() <= 600, sc.height())
    left = [w for w in (win._kl_today, win._stairs, win._kl_lang) if w.isVisible()]
    bottom = [b for _k, b in win._kl_chips._buttons if b.isVisible()] + [win._ask]
    clash = [(type(a).__name__, b.text() if hasattr(b, "text") else type(b).__name__)
             for a in left for b in bottom if in_scene(a).intersects(in_scene(b))]
    check(f"{tag}_left_column_clear_of_bottom_row", not clash, clash)
    check(f"{tag}_dock_and_lang_shown", win._stairs.isVisible() and win._kl_lang.isVisible())
    check(f"{tag}_left_column_inside_scene",
          all(sc.rect().contains(in_scene(w)) for w in left), [in_scene(w) for w in left])
    check(f"{tag}_some_chips_shown", any(b.isVisible() for _k, b in win._kl_chips._buttons))
    check(f"{tag}_chat_clear_of_chips", not any(
        in_scene(win._chat).intersects(in_scene(b)) for _k, b in win._kl_chips._buttons if b.isVisible()))
    if os.environ.get("KL_SHOT"):
        win.grab().save(os.environ["KL_SHOT"].replace(".png", f"_{wh}.png"))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}", flush=True)
os._exit(1 if fails else 0)
