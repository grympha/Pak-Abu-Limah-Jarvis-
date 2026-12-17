"""The KL skyline scene (gui/kl_scene.py, kl_city.py, kl_art.py).

    QT_QPA_PLATFORM=offscreen python tools/test_kl_scene.py
"""
import math, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32" and os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")    # offscreen has no fonts otherwise
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QPainter, QColor
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

try:
    from gui import kl_art, kl_city
    from gui.kl_scene import KLScene, ANCHORS
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

FMT = QImage.Format.Format_ARGB32_Premultiplied
TAGS = {"emas": ("Emas", "3,682.40"), "mel": ("E-mel", "3 unread"), "solat": ("Solat", "Asar 4:36"),
        "jalan": ("Jalan", "52 min"), "akaun": ("Akaun", "-155.15")}

def render(w, t=None):
    W, H = w.width(), w.height()
    img = QImage(W, H, FMT); img.fill(0)
    p = QPainter(img); w._render(p, W, H, 1.0, w._t if t is None else t); p.end()
    return img

def stats(img, step=7):
    cols, total, n = set(), 0, 0
    for y in range(0, img.height(), step):
        for x in range(0, img.width(), step):
            c = img.pixel(x, y)
            cols.add(c & 0xF0F0F0)
            total += ((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)
            n += 1
    return len(cols), total / n / 3

w = KLScene(); w.resize(1280, 720)

# 1. day and night render, are not blank, night is darker
w.set_mode("day"); day = render(w)
w.set_mode("night"); night = render(w)
dc, dl = stats(day); nc, nl = stats(night)
check("day_not_blank", dc > 60, dc)
check("night_not_blank", nc > 40, nc)
check("night_darker_than_day", nl < dl * .6, (nl, dl))
w.set_mode("nonsense"); check("odd_mode_is_day", w._mode == "day")
w.set_mode("day")

# 2. tags: only the given ones are drawn; tag_at finds them; empty sky is None
w.set_tags({"emas": TAGS["emas"], "solat": TAGS["solat"], "bogus": ("x", "y")})
pts = {tid: (x, y) for tid, x, y in w._tag_points(w._t, w.width(), w.height())}
check("only_given_tags", set(pts) == {"emas", "solat"}, set(pts))
ok = all(w.tag_at(x, y) == tid for tid, (x, y) in pts.items())
check("tag_at_finds_tag", ok, pts)
check("tag_at_empty_sky_none", w.tag_at(w.width() * .02, 8) is None)
w.set_tags({}); a = render(w, 20.0)
w.set_tags({"emas": TAGS["emas"]}); b = render(w, 20.0)
ex, ey = pts["emas"]
diff = sum(1 for dy in range(-30, 10, 3) for dx in range(-30, 31, 3)
           if 0 <= ex + dx < 1280 and 0 <= ey + dy < 720 and a.pixel(int(ex + dx), int(ey + dy)) != b.pixel(int(ex + dx), int(ey + dy)))
check("tag_is_drawn_where_hit", diff > 20, diff)
w.set_tags(TAGS)
check("all_five_tags", len(w._tag_points(w._t, 1280, 720)) == 5)
for bad in (None, 5, "x", {"mel": None}, {"mel": ("only label",)}, {"akaun": "plain"}):
    try:
        w.set_tags(bad); render(w)
    except Exception as e:
        check(f"odd_tags_{bad!r}", False, e)
w.set_tags(TAGS)

# 3. clicking a tag emits tag_clicked with its id (and empty sky emits nothing)
got = []
w.tag_clicked.connect(got.append)
w.show(); app.processEvents()
tx, ty = next((x, y) for tid, x, y in w._tag_points(w._t, w.width(), w.height()) if tid == "solat")
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(tx), int(ty)))
check("click_emits_tag_id", got == ["solat"], got)
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(10, 8))
check("click_sky_emits_nothing", got == ["solat"], got)
w.hide(); app.processEvents()
check("timer_stops_when_hidden", not w._timer.isActive())

# 4. cards: defaults have no made-up news; empty and odd input don't crash
check("default_cards_no_berita", kl_art.DEFAULT_CARDS and all(c[0] != "berita" for c in kl_art.DEFAULT_CARDS))
check("scene_default_cards_no_berita", all(c[0] != "berita" for c in w._ads.cards) and len(w._ads.cards) == 10)
check("all_pictures_known", all(c[1] in kl_art.PICS for c in kl_art.CARDS) and len(kl_art.PICS) == 12)
for name, cards in (("empty", []), ("none", None), ("junk", [1, "x", None, ("a",), ("makanan", "nope", "t", "a", "b"),
                    ("zzz", "satay", "t", "a", "b"), ("makanan", "satay", None, 3, "ok")]), ("not_list", 42),
                    ("berita_ok", [("berita", "news", "Tajuk", "satu", "dua")])):
    try:
        w.set_cards(cards)
        for t in (1.0, 6.5, 13.9):                 # 6.5/13.9: in the wipe between cards
            render(w, t)
        check(f"cards_{name}_safe", True)
    except Exception as e:
        check(f"cards_{name}_safe", False, e)
w.set_cards([("makanan", "satay", None, 3, "ok")])
check("cards_cleaned", w._ads.cards == [("makanan", "satay", "", "3", "ok")], w._ads.cards)
w.set_cards(None)

# every picture paints at several times without error
img = QImage(160, 72, FMT)
ad = kl_art.AdPainter(kl_art.CARDS)
try:
    for i in range(len(kl_art.CARDS)):
        for t in (0.0, 3.3, 6.95):
            ad.paint(img, i, t + i * 7)
    check("all_pictures_paint", True)
except Exception as e:
    check("all_pictures_paint", False, e)

# 5. state, voice, labels and wave height change the picture; odd input is safe
base = render(w, 30.0)
w.set_state("think"); w.set_labels({"think": "Limah is thinking…"}); th = render(w, 30.0)
check("state_changes_picture", base != th)
w.set_state("???"); check("odd_state_is_idle", w._state == "idle")
w.set_voice(0.9); check("voice_still_frame_applies", w._voice == 0.9 or w._timer.isActive())
for v in (None, "x", float("nan"), -3, 7):
    try: w.set_voice(v)
    except Exception as e: check(f"odd_voice_{v!r}", False, e)
w.set_voice(0); w.set_labels("nope"); w.set_labels({"idle": None, "zzz": "x"})
check("labels_kept", w._labels["idle"] == "Limah · sedia membantu")
w.set_wave_y(300); hi = render(w, 30.0); w.set_wave_y("x"); w.set_wave_y(150)
check("wave_y_moves_wave", hi != render(w, 30.0))

# 6. it moves over time
check("animates", render(w, 30.0) != render(w, 31.0))

# 7. fast enough
w.set_mode("day")
ms = w.frame_ms(30)
print(f"        frame_ms 1280x720 day: {ms:.1f} ms")
check("frame_under_25ms_1280", ms < 25, f"{ms:.1f} ms")
w.set_mode("night")
ms = w.frame_ms(30)
print(f"        frame_ms 1280x720 night: {ms:.1f} ms")
check("frame_under_25ms_1280_night", ms < 25, f"{ms:.1f} ms")

# 8. odd sizes never raise
try:
    for W, H in ((1, 1), (40, 30), (2400, 300)):
        w.resize(W, H); render(w)
    check("odd_sizes_safe", True)
except Exception as e:
    check("odd_sizes_safe", False, e)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
