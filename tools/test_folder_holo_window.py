"""Folder hologram in the window: open, dim, gestures, close rules. No camera,
no real folders (a temp folder is the only allowed root).

    python tools/test_folder_holo_window.py
"""
import os, sys, time, tempfile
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

from core import gestures as G
made = []
class FakeWorker:
    def __init__(self, on_gesture, on_status=None, on_pointer=None, **k):
        self.on_gesture, self.on_status, self.on_pointer = on_gesture, on_status, on_pointer
        self.alive, self.paused, self.pointer_mode = False, [], []
        made.append(self)
    def start(self): self.alive = True
    def stop(self): self.alive = False
    def pause(self, on): self.paused.append(on)
    def is_alive(self): return self.alive
    def set_pointer_mode(self, on): self.pointer_mode.append(on)
G.Worker = FakeWorker

from core import folder_view as FV
tmp = Path(tempfile.mkdtemp()).resolve()
FV._roots_override = [tmp]
(tmp / "Sub").mkdir()
for i in range(3):
    (tmp / f"note{i}.txt").write_text(f"isi nota {i}", encoding="utf-8")
started = []
FV.os.startfile = lambda p: started.append(str(p))

from gui.look import LOOK
LOOK["panels"] = "rumah"
from gui.window import MainWindow
import ui as UI

def pump(secs=0.2):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents(); time.sleep(0.01)

def wait(cond, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()

win = MainWindow(""); win.resize(1300, 850); win.show(); pump()
logs = []
win._log_sig.connect(logs.append)
_orig_append = win._log.append_log
win._log.append_log = lambda t: (logs.append(t), _orig_append(t))
ui = UI.JarvisUI.__new__(UI.JarvisUI)
ui._win = win
check("ui_methods", all(hasattr(UI.JarvisUI, m) for m in ("show_folder", "folder_command", "hide_folder", "folder_is_open")))

def opacity(w):
    eff = w.graphicsEffect()
    return 1.0 if eff is None or not hasattr(eff, "opacity") else eff.opacity()

# ── gestures off: opening says so, makes no worker ───────────────────────────
win._content_panel.show(); pump()
ui.show_folder(str(tmp))
check("opens", wait(lambda: win.folder_open() and win._folder_holo.view() == "tiles"
                    and len(win._folder_holo._entries) == 4))
check("is_open_flag", ui.folder_is_open())
check("visible", win._folder_holo.isVisible())
check("listing_order", [e.name for e in win._folder_holo._entries][:1] == ["Sub"])
pump(0.6)
check("dimmed", opacity(win._content_panel) <= 0.3, opacity(win._content_panel))
check("gestures_off_note", any("GESTURES" in l for l in logs), logs[-5:])
check("no_worker_when_off", not made, made)

ui.folder_command("pick", "2")
check("voice_pick_preview", wait(lambda: win._folder_holo.view() == "preview"))
ui.folder_command("open_app")
check("open_app", wait(lambda: started == [str(tmp / win._folder_holo._pv_path.split("\\")[-1].split("/")[-1])]), started)
ui.folder_command("back")
check("back_to_tiles", wait(lambda: win._folder_holo.view() == "tiles"))
ui.folder_command("back")
check("top_note", wait(lambda: "top of your folders" in win._folder_holo._note.lower()), win._folder_holo._note)

# ── gestures on while open: pointer mode on ──────────────────────────────────
win._set_gestures(True); pump()
w = made[-1]
check("worker_pointer_on", w.pointer_mode and w.pointer_mode[-1] is True, w.pointer_mode)
check("worker_has_on_pointer", callable(w.on_pointer))
r = win._folder_holo.tile_rect(1)
hw, hh = win._folder_holo.width(), win._folder_holo.height()
w.on_pointer("point", r.center().x() / hw, r.center().y() / hh); pump()
check("pointer_hot", win._folder_holo.hot() == 1, win._folder_holo.hot())
w.on_pointer("pinch");
check("pinch_previews", wait(lambda: win._folder_holo.view() == "preview"))
w.on_pointer("swipe", "down")
check("swipe_down_back", wait(lambda: win._folder_holo.view() == "tiles"))

w.on_gesture("clear"); pump(0.6)
check("peace_closes", not win.folder_open() and not win._folder_holo.isVisible())
check("undimmed", opacity(win._content_panel) >= 0.99, opacity(win._content_panel))
check("pointer_off", w.pointer_mode[-1] is False, w.pointer_mode)
check("panel_still_open", win._content_panel.isVisible())

# ── something else takes the centre ──────────────────────────────────────────
ui.show_folder(str(tmp))
check("reopen", wait(lambda: win.folder_open()))
win._image_open_sig.emit(str(tmp / "nope.png"), "x"); pump(0.6)
check("image_closes", not win.folder_open())
check("image_undims", opacity(win._content_panel) >= 0.99)
ui.show_folder(str(tmp)); wait(lambda: win.folder_open())
win._cam_stream_sig.emit(True); pump()
check("camera_closes", not win.folder_open())
win._cam_stream_sig.emit(False); pump()

# ── refusals ─────────────────────────────────────────────────────────────────
n = len(logs)
ui.show_folder("C:/Windows"); pump(0.5)
check("refuses_outside", not win.folder_open() and any("only show your own" in l.lower() for l in logs[n:]), logs[n:])

win._set_gestures(False); pump()
ui.show_folder(str(tmp)); wait(lambda: win.folder_open())
win._set_gestures(True); pump()
check("gestures_on_after_open", made[-1].pointer_mode[-1:] == [True], made[-1].pointer_mode)
ui.hide_folder(); pump(0.6)
check("hide_folder", not win.folder_open() and made[-1].pointer_mode[-1] is False)
check("confirm_not_dimmed", not hasattr(win, "_confirm_banner") or win._confirm_banner.graphicsEffect() is None
      or opacity(win._confirm_banner) >= 0.99)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
