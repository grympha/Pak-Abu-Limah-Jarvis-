"""Minimise -> hides to the system tray; the tray icon brings it back and has
Show / Mute / Quit. No real tray needed (offscreen).

    python tools/test_tray.py
"""
import os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon
from PyQt6.QtCore import Qt
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1
def pump(n=20):
    for _ in range(n):
        app.processEvents(); time.sleep(0.01)

from memory import config_manager as CM
CM.update_config = lambda **kw: None
for fn in ("save_ui_look", "save_hud_style", "save_plugin_config", "save_wake_word_enabled"):
    if hasattr(CM, fn): setattr(CM, fn, lambda *a, **k: None)
from plugins import malaysia as PM
PM._fetch_day = lambda zone: None

from gui import tray as T
T.Tray.available = staticmethod(lambda: True)      # offscreen has no tray
from gui.window import MainWindow
win = MainWindow(""); win.resize(1200, 800); win.show(); pump()
tr = T.Tray(win)
pump()

check("icon_made", isinstance(tr.icon, QSystemTrayIcon) and not tr.icon.icon().isNull())
check("tooltip_names_assistant", win._assistant_name in tr.icon.toolTip(), tr.icon.toolTip())
names = [a.text() for a in tr.menu.actions() if a.text()]
check("menu_items", any("Show" in n for n in names) and any("Mute" in n or "Unmute" in n for n in names)
      and any("Quit" in n for n in names), names)

win.showMinimized(); pump(40)
check("minimise_hides_to_tray", not win.isVisible(), (win.isVisible(), win.windowState()))

tr._on_activated(QSystemTrayIcon.ActivationReason.Trigger); pump()
check("click_restores", win.isVisible() and not (win.windowState() & Qt.WindowState.WindowMinimized),
      (win.isVisible(), win.windowState()))

was = win._muted
tr.act_mute.trigger(); pump()
check("menu_mute_toggles", win._muted is (not was))
check("mute_label_follows", ("Unmute" in tr.act_mute.text()) == win._muted, tr.act_mute.text())
tr.act_mute.trigger(); pump()

T.Tray.available = staticmethod(lambda: False)
win.showMinimized(); pump(40)
check("no_tray_plain_minimise", win.isVisible() or bool(win.windowState() & Qt.WindowState.WindowMinimized))
T.Tray.available = staticmethod(lambda: True)
win.showNormal(); pump()

# ✕ (close) hides to the tray too, and the app keeps running
from PyQt6.QtGui import QCloseEvent
ev = QCloseEvent()
app.sendEvent(win, ev); pump(20)
check("close_hides_to_tray", not ev.isAccepted() and not win.isVisible(), (ev.isAccepted(), win.isVisible()))
tr.restore(); pump()
check("restored_after_close", win.isVisible())

T.Tray.available = staticmethod(lambda: False)
ev = QCloseEvent(); app.sendEvent(win, ev); pump()
check("no_tray_close_really_closes", ev.isAccepted())
T.Tray.available = staticmethod(lambda: True)
win.show(); pump()

quits = []
app.quit = lambda: quits.append(1)
tr.act_quit.trigger(); pump(20)
check("quit_really_quits", quits == [1] and not win.isVisible(), (quits, win.isVisible()))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
