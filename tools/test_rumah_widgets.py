"""gui/rumah.py: the Rumah Kayu widgets and their words in English and Malay.

    python tools/test_rumah_widgets.py
"""
import datetime as dt, json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QLineEdit
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

en = json.loads((ROOT / "locales/en.json").read_text(encoding="utf-8"))
ms = json.loads((ROOT / "locales/ms.json").read_text(encoding="utf-8"))
ken = {k for k in en if k.startswith("rumah.")}; kms = {k for k in ms if k.startswith("rumah.")}
check("rumah_words_exist", len(ken) >= 20, len(ken))
check("every_english_word_has_malay", ken <= kms, sorted(ken - kms))
check("every_malay_word_has_english", kms <= ken, sorted(kms - ken))
check("no_empty_words", all(en[k].strip() and ms[k].strip() for k in ken & kms))

try:
    from gui import rumah as R
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)
from core import i18n
import time as _time
def lang(tag):
    i18n._tag_cache["tag"], i18n._tag_cache["at"] = tag, _time.monotonic() + 1e6

d = dt.datetime(2026, 12, 15, 17, 58)
check("date_ms", R.date_text(d, "ms") == "Selasa, 15 Disember 2026", R.date_text(d, "ms"))
check("date_en", R.date_text(d, "en") == "Tuesday, 15 December 2026", R.date_text(d, "en"))
check("hijri_ms", R.hijri_text("1448-07-05", "ms") == "5 Rejab 1448", R.hijri_text("1448-07-05", "ms"))
check("hijri_en", R.hijri_text("1448-07-05", "en") == "5 Rajab 1448", R.hijri_text("1448-07-05", "en"))
check("hijri_junk", R.hijri_text("<b>", "ms") == "" and R.hijri_text(None, "en") == "" and R.hijri_text("1448-13-01", "ms") == "")

for h, want_ms, want_en in ((9, "Selamat pagi", "Good morning"), (13, "Selamat tengah hari", "Good afternoon"),
                            (16, "Selamat petang", "Good afternoon"), (21, "Selamat malam", "Good evening"),
                            (3, "Selamat malam", "Good evening")):
    lang("ms"); g = R.greeting(h, "Grympha")
    check(f"greet_ms_{h}", g == f"{want_ms}, Grympha.", g)
    lang("en"); g = R.greeting(h, "Grympha")
    check(f"greet_en_{h}", g == f"{want_en}, Grympha.", g)
lang("ms"); check("greet_no_name", R.greeting(9, "") == "Selamat pagi.", R.greeting(9, ""))

DAY = {"fajr": "05:58", "syuruk": "07:09", "dhuhr": "13:11", "asr": "16:34", "maghrib": "19:08", "isha": "20:23", "hijri": "1448-07-05"}
lang("ms"); s = R.next_prayer_text(DAY, d)
check("next_prayer_ms", s == "Maghrib dalam 1 jam 10 minit", s)
lang("en"); s = R.next_prayer_text(DAY, d)
check("next_prayer_en", s == "Maghrib in 1 h 10 min", s)
s = R.next_prayer_text(DAY, dt.datetime(2026, 12, 15, 19, 0))
check("next_prayer_under_an_hour", s == "Maghrib in 8 min", s)
s = R.next_prayer_text(DAY, dt.datetime(2026, 12, 15, 21, 0))
check("next_prayer_after_isyak", s and "Maghrib" not in s, s)
check("next_prayer_no_data", R.next_prayer_text(None, d) == "")

# widgets
lang("ms")
card = R.PrayerCard()
card.set_day(None, "Kuala Lumpur")
txt = " ".join(l.text() for l in card.findChildren(QLabel))
check("prayer_card_offline", "tiada" in txt.lower(), txt)
card.set_day(DAY, "Kuala Lumpur", now=d)
check("prayer_card_rows", card.rows() == [("Subuh", "05:58", "done"), ("Zohor", "13:11", "done"), ("Asar", "16:34", "done"),
                                          ("Maghrib", "19:08", "next"), ("Isyak", "20:23", "")], card.rows())

chat = R.ChatView(ai_name="Pak Abu")
chat.add_line("You: tanya Claude")
chat.add_line("Pak Abu: Claude kata nasi lemak.")
chat.add_line("SYS: Pak Abu sedia.")
chat.add_line("ERR: something broke")
kinds = chat.kinds()
check("chat_kinds", kinds == ["you", "ai", "sys", "err"], kinds)
for i in range(400):
    chat.add_line(f"You: {i}")
check("chat_is_capped", len(chat.kinds()) <= R.ChatView.MAX, len(chat.kinds()))

# the newest message stays in sight, even a long wrapped answer that grows after layout
import time as _t2
def settle(ms=400):
    end = _t2.monotonic() + ms / 1000
    while _t2.monotonic() < end:
        app.processEvents(); _t2.sleep(0.01)
tall = R.ChatView(ai_name="Pak Abu")
tall.resize(330, 420); tall.show(); settle()
for i in range(6):
    tall.add_line("You: soalan " + str(i))
    tall.add_line("Pak Abu: " + ("jawapan panjang yang perlu dibalut ke beberapa baris " * 8))
    settle(60)
settle()
bar = tall._area.verticalScrollBar()
check("chat_scrolls_to_newest", bar.maximum() > 0 and bar.value() == bar.maximum(),
      (bar.value(), bar.maximum()))
bar.setValue(0); settle(100)
tall.add_line("Pak Abu: satu lagi")
settle()
check("chat_leaves_reader_scrolled_up", bar.value() < bar.maximum() // 2, (bar.value(), bar.maximum()))
tall.add_line("You: hello")
settle()
check("own_message_jumps_to_newest", bar.value() == bar.maximum(), (bar.value(), bar.maximum()))
tall.hide()

comp = R.ComputerCard()
comp.set_values(35, 59, 80); comp.set_windows(7)
check("computer_values", comp.values() == (35, 59, 80), comp.values())

edit = QLineEdit()
ask = R.AskBar(edit, on_attach=lambda: None, on_mic=lambda: None, on_stop=lambda: None, ai_name="Pak Abu")
dock = R.StairDock({k: (lambda: None) for k in R.StairDock.KEYS})
head = R.RumahHeader(ai_name="Pak Abu", user_name="Grympha", emblem="keris", on_language=lambda t: None)

def words():
    out = [b.text() for b in dock.findChildren(QPushButton)] + [edit.placeholderText(), card.title(), chat.title(), comp.title(), head.tagline()]
    return out

lang("ms"); [w.retranslate() for w in (card, chat, comp, ask, dock, head)]
m = words()
check("malay_words_on_widgets", "TETAPAN" in m and "RUPA" in m and "WAKTU SOLAT" in m and "PERBUALAN" in m and any("Tanya" in x for x in m), m)
lang("en"); [w.retranslate() for w in (card, chat, comp, ask, dock, head)]
e = words()
check("english_words_on_widgets", "SETUP" in e and "LOOK" in e and "PRAYER TIMES" in e and "CONVERSATION" in e, e)
check("retranslate_round_trip", not ({"TETAPAN", "RUPA", "WAKTU SOLAT", "PERBUALAN", "KOMPUTER"} & set(e)), e)

called = []
dock2 = R.StairDock({k: (lambda k=k: called.append(k)) for k in R.StairDock.KEYS})
for b in dock2.findChildren(QPushButton): b.click()
check("dock_tiles_call_their_action", called == list(R.StairDock.KEYS), called)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
