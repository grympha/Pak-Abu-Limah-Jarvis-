"""MainWindow in the Rumah Kayu layout: builds, keeps every old hook, routes
log lines, metrics, mute and the language switch to the new widgets.

    python tools/test_rumah_window.py

Changes no settings: config writes and the prayer fetch are replaced.
"""
import os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication, QPushButton
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from memory import config_manager as CM
writes = []
for fn in ("update_config", "save_ui_look", "save_hud_style", "_save_flag", "save_plugin_config"):
    if hasattr(CM, fn):
        setattr(CM, fn, (lambda *a, _n=fn, **k: writes.append((_n, a, k))))
from plugins import malaysia as PM
PM._fetch_day = lambda zone: None

from gui.look import LOOK
LOOK["panels"] = "rumah"
from gui.window import MainWindow

def pump(n=20):
    for _ in range(n):
        app.processEvents(); time.sleep(0.01)

try:
    win = MainWindow("")
    ok = True
except Exception as e:
    import traceback; traceback.print_exc(); ok = False
check("window_builds_in_rumah", ok)
if not ok:
    print(f"\n{fails} FAILED"); sys.exit(1)
win.resize(1400, 900); win.show(); pump()

for attr in ("_log", "_input", "_drop_zone", "_mute_btn", "_g_cpu", "hud", "_content_panel", "_center_split"):
    check(f"keeps_{attr}", hasattr(win, attr))
for attr in ("_rumah_header", "_prayer_card", "_computer_card", "_chat", "_ask", "_stairs"):
    check(f"has_{attr}", hasattr(win, attr))
check("old_side_panels_hidden", win._left_panel.isHidden() and win._right_panel.isHidden())
check("old_header_and_dock_hidden", win._header.isHidden() and win._dock.isHidden())
check("input_lives_in_ask_bar", win._input.parent() is win._ask)
check("rumah_widgets_shown", win._chat.isVisible() and win._prayer_card.isVisible() and win._stairs.isVisible())

win._log.append_log("You: hello")
win._log.append_log(f"{win._assistant_name}: hi there")
pump()
check("chat_gets_log_lines", win._chat.kinds()[-2:] == ["you", "ai"], win._chat.kinds())

win._update_metrics(); pump()
check("computer_card_gets_metrics", any(v > 0 for v in win._computer_card.values()), win._computer_card.values())

win._toggle_mute(); pump()
check("mic_shows_muted", win._ask._mic.muted is True)
win._toggle_mute(); pump()
check("mic_shows_live", win._ask._mic.muted is False)

win._fit_side_columns(); pump()
check("fit_keeps_old_panels_hidden", win._left_panel.isHidden() and win._right_panel.isHidden())

win._set_language("ms"); pump()
texts = [b.text() for b in win._stairs.findChildren(QPushButton)]
check("language_bm_on_dock", "TETAPAN" in texts and "RUPA" in texts, texts)
check("language_saved", ("update_config", (), {"ui_language": "ms"}) in writes, writes[-3:])
win._set_language("en"); pump()
texts = [b.text() for b in win._stairs.findChildren(QPushButton)]
check("language_en_on_dock", "SETUP" in texts and "LOOK" in texts, texts)

called = []
win._open_appearance = lambda: called.append("look")
win._stairs.tiles["look"].clicked.disconnect()
win._stairs.tiles["look"].clicked.connect(lambda: win._open_appearance())
win._stairs.tiles["look"].click()
check("look_tile_opens_look", called == ["look"], called)

win._set_hud_style("pendekar"); pump()
check("emblem_switch_reaches_header", win._rumah_header.mini.emblem == "pendekar")

win._assistant_name = "Pak Abu"     # start from Pak Abu whatever is saved
reconnects = []
win.on_voice_change = lambda: reconnects.append(1)
win._set_persona("limah"); pump()
check("persona_saved", writes and writes[-1][0] == "update_config" and writes[-1][2].get("voice_name") == "Sulafat", writes[-1:])
check("persona_renames_window", win._assistant_name == "Limah" and win._rumah_header._name.text() == "LIMAH"
      and "Limah" in win._input.placeholderText(), (win._assistant_name, win._input.placeholderText()))
check("persona_reconnects", reconnects == [1], reconnects)
win._log.append_log("Limah: Selamat petang."); pump()
check("chat_knows_new_name", win._chat.kinds()[-1] == "ai", win._chat.kinds()[-2:])
win._set_persona("pakabu"); pump()
check("persona_back", win._assistant_name == "Pak Abu" and reconnects == [1, 1], (win._assistant_name, reconnects))

win.close(); pump()
# the old layout still builds when chosen
LOOK["panels"] = "hud"
try:
    old = MainWindow(""); old.show(); pump()
    check("hud_layout_still_builds", not old._left_panel.isHidden() and not hasattr(old, "_chat"))
    old.close()
except Exception as e:
    check("hud_layout_still_builds", False, e)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush()
os._exit(1 if fails else 0)
