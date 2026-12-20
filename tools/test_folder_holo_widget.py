"""Folder hologram widget: tiles, pointer, pinch, swipes, previews (gui/folder_holo.py).
Offscreen; no real files are opened.

    python tools/test_folder_holo_widget.py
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

from core.folder_view import Entry
from core.folder_preview import Preview
from gui.folder_holo import FolderHolo
from PyQt6.QtCore import Qt

base = "C:\\Users\\User\\Downloads"
entries = [Entry(f"Folder {i}", f"{base}\\Folder {i}", True, "folder", 0.0, 0) for i in range(3)]
entries += [Entry(f"file{i}.pdf", f"{base}\\file{i}.pdf", False, "pdf", 1000.0 - i, 100) for i in range(24)]

w = FolderHolo()
w.resize(1100, 560)
w.show()
got = {"folder": [], "preview": [], "open": [], "closed": 0}
w.want_folder.connect(got["folder"].append)
w.want_preview.connect(lambda p, n: got["preview"].append((p, n)))
w.want_open.connect(got["open"].append)
w.closed.connect(lambda: got.__setitem__("closed", got["closed"] + 1))

w.set_listing(base, entries, "Downloads")
check("tiles_view", w.view() == "tiles" and w.page() == 0, (w.view(), w.page()))

def aim(i):
    r = w.tile_rect(i)
    w.pointer(r.center().x() / w.width(), r.center().y() / w.height())

aim(0)
check("hot_from_pointer", w.hot() == 0, w.hot())
w.pinch()
check("pinch_folder", got["folder"] == [entries[0].path], got["folder"])
aim(5)
check("hot_other", w.hot() == 5, w.hot())
w.pinch()
check("pinch_file_previews", got["preview"] == [(entries[5].path, 0)], got["preview"])
check("pinch_file_says_opening", "opening" in w._note.lower() and entries[5].name in w._note, w._note)
w.pointer(0.02, 0.95)                # the top-left corner is the Back button now
check("hot_none_far", w.hot() == -1, w.hot())
w.pinch()
check("pinch_nothing", len(got["preview"]) == 1 and len(got["folder"]) == 1)

w.swipe("left")
check("next_page", w.page() == 1, w.page())
w.swipe("right")
check("previous_page", w.page() == 0, w.page())
w.swipe("right")
check("no_page_before_first", w.page() == 0)
w.pick(4)
check("pick_file", got["preview"][-1] == (entries[3].path, 0), got["preview"])
w.swipe("left"); w.swipe("left"); w.swipe("left")
check("last_page_stops", w.page() == 2, w.page())
w.pick(1)
check("pick_on_page", got["preview"][-1] == (entries[24].path, 0), got["preview"])

w.set_note("I won't open that kind of file from here")
pdf = Preview("pdf", "file5.pdf", "3 pages · 1 KB", None, None, 0, 3)
w.set_preview(entries[5].path, pdf)
check("preview_view", w.view() == "preview")
w.swipe("left")
check("pdf_next_page", got["preview"][-1] == (entries[5].path, 1), got["preview"])
w.pinch()
check("pinch_opens", got["open"] == [entries[5].path], got["open"])
img = w.grab()
check("paints_preview", not img.isNull())
w.swipe("down")
check("down_back_to_tiles", w.view() == "tiles")
w.swipe("down")
check("down_in_tiles_goes_up", got["folder"][-1] == "..", got["folder"])

txt = Preview("text", "notes.txt", "1 KB", None, "\n".join(f"line {i}" for i in range(400)), 0, 1)
w.set_preview(f"{base}\\notes.txt", txt)
s0 = w.text_offset()
w.swipe("left")
check("text_next_screen", w.text_offset() > s0, (s0, w.text_offset()))
w.swipe("right")
check("text_back_screen", w.text_offset() == s0)

vid = Preview("video", "clip.mp4", "1 KB", None, None, 0, 1)
try:
    w.set_preview(f"{base}\\clip.mp4", vid)
    w.swipe("down")
    check("video_preview_safe", w.view() == "tiles")
except Exception as e:
    check("video_preview_safe", False, e)

card = Preview("card", "x.zip", "1 KB", None, None, 0, 1)
w.set_preview(f"{base}\\x.zip", card)
check("paints_card", not w.grab().isNull())

w.set_listing(base, entries, "Downloads")
check("paints_tiles", not w.grab().isNull())
w.set_listing(base, [], "Empty")
check("empty_folder_paints", not w.grab().isNull() and w.hot() == -1)
n_before = len(got["preview"])
w.pick(1)
check("pick_empty_nothing", len(got["preview"]) == n_before, got["preview"])

old = [Entry("ancient.txt", f"{base}\\ancient.txt", False, "text", -1e11, 1),
       Entry("future.txt", f"{base}\\future.txt", False, "text", 1e14, 1)]
w.set_listing(base, old, "Odd dates")
check("odd_dates_paint", not w.grab().isNull())
w.set_listing(base, entries, "Downloads")
from PyQt6.QtWidgets import QWidget as _QW
bar = _QW(w.parentWidget()) if w.parentWidget() else None
host = _QW(); host.resize(1100, 560); host.show()
w.setParent(host); w.setGeometry(0, 0, 1100, 560); w.show()
bar = _QW(host); bar.setGeometry(200, 480, 600, 50); bar.show()
check("floor_default", abs(w.floor_y() - 560) < 1, w.floor_y())
w.keep_above(bar)
check("floor_above_bar", w.floor_y() <= 480, w.floor_y())
check("paints_with_bar", not w.grab().isNull())
# ── the ring glides, the highlight does not flicker ──
w.set_listing(base, entries, "Downloads")
r0, r1 = w.tile_rect(0), w.tile_rect(1)
w.pointer(r0.center().x() / w.width(), r0.center().y() / w.height())
w.advance(1.0)
check("ring_settles", w.ring_pos() is not None and abs(w.ring_pos().x() - r0.center().x()) < 2, w.ring_pos())
w.pointer(r1.center().x() / w.width(), r1.center().y() / w.height())
w.advance(1 / 60)
rx = w.ring_pos().x()
check("ring_glides", r0.center().x() < rx < r1.center().x(), (r0.center().x(), rx, r1.center().x()))
w.pointer(r0.center().x() / w.width(), r0.center().y() / w.height())
mid = (r0.center().x() + r1.center().x()) / 2 + (r1.center().x() - r0.center().x()) * 0.06
w.pointer(mid / w.width(), r0.center().y() / w.height())
check("hot_holds_near_edge", w.hot() == 0, w.hot())
w.pointer((r1.center().x() - 2) / w.width(), r1.center().y() / w.height())
check("hot_moves_when_clear", w.hot() == 1, w.hot())

# ── mouse wheel pages, like a swipe ──
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtCore import QPoint, QPointF as _QPF
def wheel(dy):
    ev = QWheelEvent(_QPF(50, 50), _QPF(50, 50), QPoint(0, 0), QPoint(0, dy), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)
w.set_listing(base, entries, "Downloads")
wheel(-120)
check("wheel_down_next_page", w.page() == 1, w.page())
wheel(120)
check("wheel_up_previous_page", w.page() == 0, w.page())

check("timer_runs_when_shown", w.animating())
w.hide()
check("timer_stops_when_hidden", not w.animating())

w.show(); w.set_listing(base, entries, "Downloads")
w.pick(6); w.set_preview(entries[5].path, Preview("text", entries[5].name, "", None, "isi", 0, 1))
check("preview_clears_opening_note", w._note == "", w._note)

# ── mouse: hover lights a tile, click opens it; a Back button ──
from PyQt6.QtTest import QTest
from PyQt6.QtCore import QPoint as _QP
def at(rect):
    return _QP(int(rect.center().x()), int(rect.center().y()))
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtCore import QEvent
def move(pt):          # offscreen Qt drops QTest.mouseMove without a button: send the event
    QApplication.sendEvent(w, QMouseEvent(QEvent.Type.MouseMove, _QPF(pt), _QPF(pt), Qt.MouseButton.NoButton,
                                          Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
w.clear_pointer()
w.set_listing(base, entries, "Downloads")
got["folder"].clear(); got["preview"].clear()
left = []
w.left_preview.connect(lambda: left.append(1))
move(at(w.tile_rect(4)))
check("mouse_hover_lights_tile", w.hot() == 4, w.hot())
check("mouse_draws_no_hand_ring", w.ring_pos() is None, w.ring_pos())
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(w.tile_rect(4)))
check("mouse_click_file_previews", got["preview"] == [(entries[4].path, 0)], got["preview"])
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(w.tile_rect(1)))
check("mouse_click_folder_opens", got["folder"] == [entries[1].path], got["folder"])
move(_QP(3, w.height() // 2))
check("mouse_off_tiles_unlights", w.hot() == -1, w.hot())

br = w.back_rect()
check("back_button_shown", br.width() > 20 and br.height() > 10 and br.top() < w.height() * 0.2, br)
got["folder"].clear()
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(br))
check("back_in_folder_goes_up", got["folder"] == [".."], got["folder"])

w.set_preview(entries[5].path, Preview("text", entries[5].name, "", None, "isi", 0, 1))
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(w.back_rect()))
check("back_in_preview_to_tiles", w.view() == "tiles" and left, (w.view(), left))

w.set_preview(entries[5].path, Preview("text", entries[5].name, "", None, "isi", 0, 1))
got["open"].clear()
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, _QP(w.width() // 2, w.height() // 2))
check("click_on_preview_opens_nothing", got["open"] == [] and w.view() == "preview", (got["open"], w.view()))
QTest.mouseClick(w, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, _QP(w.width() // 2, w.height() // 2))
check("right_click_is_back", w.view() == "tiles", w.view())

got["folder"].clear()
QTest.keyClick(w, Qt.Key.Key_Backspace)
check("backspace_is_back", got["folder"] == [".."], got["folder"])

w.set_preview(entries[5].path, Preview("text", entries[5].name, "", None, "isi", 0, 1))
b = w.back_rect()
w.pointer(b.center().x() / w.width(), b.center().y() / w.height())
w.pinch()
check("hand_pinch_on_back", w.view() == "tiles" and not got["open"], (w.view(), got["open"]))

# ── thumbnails: asked for per page, painted when they land ──
asked = []
w.want_thumbs.connect(lambda paths: asked.append(list(paths)))
w.set_listing(base, entries, "Downloads")
first = [e.path for e in entries[:12] if not e.is_dir]
check("asks_thumbs_for_page", asked and asked[-1] == first, asked[-1:] )
import io as _io
from PIL import Image as _Im
buf = _io.BytesIO(); _Im.new("RGB", (60, 40), (10, 200, 90)).save(buf, "PNG")
w.set_thumb(entries[3].path, ("image", buf.getvalue()))
w.set_thumb(entries[4].path, ("text", "baris satu\nbaris dua"))
check("thumb_kept", w.has_thumb(entries[3].path) and w.has_thumb(entries[4].path))
w.set_thumb(entries[5].path, ("image", b"not a png"))
check("bad_thumb_ignored", not w.has_thumb(entries[5].path))
asked.clear()
w.swipe("left")
check("asks_next_page_without_cached", asked and entries[3].path not in asked[-1]
      and asked[-1] == [e.path for e in entries[12:24] if not e.is_dir], asked[-1:])
w.swipe("right")
check("cached_not_asked_again", not asked[-1:] or entries[3].path not in asked[-1], asked[-1:])
from PyQt6.QtGui import QImage as _QI, QPainter as _QP2
img = _QI(w.size(), _QI.Format.Format_ARGB32); pnt = _QP2(img); w.render(pnt); pnt.end()
check("paints_with_thumbs", not img.isNull())
w.set_listing(base, entries, "Downloads")
check("new_folder_keeps_cache_by_path", w.has_thumb(entries[3].path))

# ── tiles are HUD frames with cut corners, not plain boxes ──
from PyQt6.QtCore import QRectF
fr = [FolderHolo.frame_path(i) for i in range(4)]
check("frame_has_cut_corners", all(f.elementCount() >= 7 for f in fr), [f.elementCount() for f in fr])
check("one_frame_for_all", len({tuple((round(f.elementAt(k).x), round(f.elementAt(k).y)) for k in range(f.elementCount()))
                                for f in fr}) == 1)
inner = FolderHolo.frame_path(0, FolderHolo.INNER)
for key, r in FolderHolo.content_rects().items():
    check(f"content_inside_frame_{key}", inner.contains(r.adjusted(-2, -2, 2, 2)), r)
check("frame_fits_tile", all(QRectF(0, 0, 100, 100).contains(f.boundingRect()) for f in fr),
      [f.boundingRect() for f in fr])

# ── a Close button, top right ──
w.clear_pointer(); w.set_listing(base, entries, "Downloads")
cr = w.close_rect()
check("close_button_top_right", cr.width() > 20 and cr.right() > w.width() * 0.85 and cr.top() < w.height() * 0.2, cr)
check("close_not_over_back", not cr.intersects(w.back_rect()))
n0 = got["closed"]
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(cr))
check("click_close_closes", got["closed"] == n0 + 1, got["closed"])
w.set_preview(entries[5].path, Preview("text", entries[5].name, "", None, "isi", 0, 1))
QTest.mouseClick(w, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at(w.close_rect()))
check("close_works_in_preview", got["closed"] == n0 + 2, got["closed"])
c = w.close_rect()
w.pointer(c.center().x() / w.width(), c.center().y() / w.height())
w.pinch()
check("hand_pinch_on_close", got["closed"] == n0 + 3 and not got["open"][-1:] == [entries[5].path], got["closed"])
w.clear_pointer()

src = (ROOT / "gui" / "folder_holo.py").read_text(encoding="utf-8")
check("no_hardcoded_font_family", "QFont(\"" not in src and "QFont('" not in src)
import re
check("no_file_writes", not any(x in src for x in ("remove(", "unlink(", "rename(", "rmtree"))
      and not re.search(r"(?<![\w.])open\(", src))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
