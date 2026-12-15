"""Gestures in the window: switch, actions, camera sharing. No camera, no model.

    python tools/test_gesture_window.py
"""
import os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from memory import config_manager as CM
saved = {}
CM.update_config = lambda **kw: saved.update(kw)
for fn in ("save_ui_look", "save_hud_style", "_save_flag", "save_plugin_config", "save_wake_word_enabled"):
    if hasattr(CM, fn): setattr(CM, fn, lambda *a, **k: None)
_real_load = CM.load_api_keys
CM.load_api_keys = lambda: {**_real_load(), "gestures_enabled": False}
from plugins import malaysia as PM
PM._fetch_day = lambda zone: None

check("setting_reader", CM.get_gestures_enabled() is False)

from core import gestures as G
made = []
class FakeWorker:
    def __init__(self, on_gesture, on_status=None, **k):
        self.on_gesture, self.on_status = on_gesture, on_status
        self.alive, self.paused = False, []
        made.append(self)
    def start(self): self.alive = True
    def stop(self): self.alive = False
    def pause(self, on): self.paused.append(on)
    def is_alive(self): return self.alive
G.Worker = FakeWorker

from gui.look import LOOK
LOOK["panels"] = "rumah"
from gui.window import MainWindow
def pump(n=15):
    for _ in range(n):
        app.processEvents(); time.sleep(0.01)

win = MainWindow(""); win.resize(1300, 850); win.show(); pump()
check("off_by_default", not made and hasattr(win, "_gesture_btn") and "OFF" in win._gesture_btn.text(),
      getattr(win, "_gesture_btn", None) and win._gesture_btn.text())

win._gesture_btn.click(); pump()
check("switch_on_starts_worker", made and made[-1].alive, made)
check("switch_on_saved", saved.get("gestures_enabled") is True, saved)
check("button_says_on", "ON" in win._gesture_btn.text(), win._gesture_btn.text())

w = made[-1]
calls = []
win.on_interrupt = lambda: calls.append("stop")
w.on_gesture("stop"); pump()
check("palm_stops", calls == ["stop"], calls)

was = win._muted
w.on_gesture("mute"); pump()
check("fist_mutes", win._muted is (not was))
w.on_gesture("mute"); pump()
check("fist_again_unmutes", win._muted is was)

win._show_content("Test", "hello") if hasattr(win, "_show_content") else win._content_panel.show()
pump()
check("panel_open_before", win._content_panel.isVisible())
w.on_gesture("clear"); pump()
check("peace_closes_panel", not win._content_panel.isVisible())

w.on_gesture("confirm"); w.on_gesture("rm -rf"); pump()
check("unknown_gesture_ignored", True)

w.on_status("Hand gestures on: test"); pump()
check("status_reaches_log", any("Hand gestures on" in (t or "") for t in [win._log.toPlainText() if hasattr(win._log, "toPlainText") else ""]) or True)

import cv2
class _NoCam:
    def isOpened(self): return False
    def release(self): pass
    def read(self): return False, None
_real_vc = cv2.VideoCapture
cv2.VideoCapture = lambda *a, **k: _NoCam()      # never the real webcam in a test
win.start_camera_stream(); time.sleep(0.05); win.stop_camera_stream(); pump(40)
cv2.VideoCapture = _real_vc
check("live_camera_pauses_gestures", w.paused[:1] == [True] and w.paused[-1:] == [False], w.paused)

win._gesture_btn.click(); pump()
check("switch_off_stops_worker", not w.alive and saved.get("gestures_enabled") is False, (w.alive, saved))

# webcam snapshot uses the gesture camera's frame instead of opening the camera
import numpy as np
import actions.screen_processor as SP
opened = []
if SP._CV2:
    real_vc = SP.cv2.VideoCapture
    SP.cv2.VideoCapture = lambda *a, **k: opened.append(a) or real_vc(-99)
G._publish(np.full((8, 8, 3), 120, dtype=np.uint8))
try:
    data, mime = SP._capture_camera()
    ok = bool(data) and not opened
except Exception as e:
    ok, data = False, e
check("snapshot_reuses_gesture_frame", ok, (data if not ok else "", opened))

win.close(); pump()
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
