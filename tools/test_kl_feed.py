"""core/kl_feed.py and gui/kl_layout.py - the facts on the KL city screen.

    python tools/test_kl_feed.py
Fakes for every source: no network, no MT5, no email login, nothing saved.
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:500]), flush=True)
    if not ok: fails += 1

try:
    from core import kl_feed as F
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED", flush=True); os._exit(1)

# ── prayer ───────────────────────────────────────────────────────────────────
day = {"fajr": "05:58", "dhuhr": "13:12", "asr": "16:36", "maghrib": "19:14", "isha": "20:28"}
check("prayer_next", F.next_prayer(fetch_day=lambda z: day, zone_for=lambda a, b: ("WLY01", "KL"),
                                   pick=lambda d: ("Asar", "16:36")) == ("Asar", "16:36"))
check("prayer_after_isyak_is_subuh", F.next_prayer(fetch_day=lambda z: day, zone_for=lambda a, b: ("WLY01", "KL"),
                                                   pick=lambda d: None) == ("Subuh", "05:58"))
check("prayer_unusable_day", F.next_prayer(fetch_day=lambda z: None, zone_for=lambda a, b: ("WLY01", "KL")) is None)

# ── email ────────────────────────────────────────────────────────────────────
check("email_count", F.unread_count("3 unread: Ali - Invoice; Siti - Lunch") == 3)
check("email_none", F.unread_count("no unread email") == 0)
check("email_not_set_up", F.unread_count("") is None)
check("email_failed_is_unknown", F.unread_count("could not check (timeout)") is None)

# ── weather ──────────────────────────────────────────────────────────────────
w = F.weather_now("Shah Alam", today=lambda c: {"now_c": 29.4, "rain_chance_pct": 60, "place": c})
check("weather", w == {"temp": 29, "rain": 60, "place": "Shah Alam"}, w)
check("weather_empty", F.weather_now("X", today=lambda c: {"now_c": None}) is None)

# ── news ─────────────────────────────────────────────────────────────────────
rss = b"""<?xml version="1.0"?><rss><channel>
<item><title>Banjir di Kelantan surut - Berita Harian</title><source url="x">Berita Harian</source></item>
<item><title>Harga minyak turun minggu ini - Astro Awani</title></item>
<item><title>Dividen ASB 20 tahun | Sinar Harian - Sinar Harian</title><source>Sinar Harian</source></item>
<item><title></title></item>
</channel></rss>"""
heads = F.parse_headlines(rss)
check("news_titles_without_source", heads == [("Banjir di Kelantan surut", "Berita Harian"),
                                               ("Harga minyak turun minggu ini", "Astro Awani"),
                                               ("Dividen ASB 20 tahun", "Sinar Harian")], heads)
check("news_limit", len(F.parse_headlines(rss, limit=1)) == 1)
check("news_fetch_seam", F.malaysia_news(fetch=lambda url: rss)[0][0] == "Banjir di Kelantan surut")
a, b = F.split_headline("Kerajaan umum bantuan tunai baharu untuk rakyat berpendapatan rendah mulai Januari depan")
check("headline_two_lines", len(a) <= 34 and len(b) <= 34 and a and b, (a, b))
check("headline_cut_marked", b.endswith("…"), b)

# ── snapshot: one part failing does not take the rest down ───────────────────
def boom():
    raise RuntimeError("down")
s = F.snapshot({"prayer": lambda: ("Asar", "16:36"), "email": boom, "news": boom})
check("snapshot_guarded", s["prayer"] == ("Asar", "16:36") and s["email"] is None and s["news"] == [], s)

# the main page has no gold price, so its feed must not ask MT5 for one
from plugins import mt5_analyst
asked_mt5 = []
keep = (mt5_analyst.run, F.next_prayer, F.unread_count, F.weather_now, F.malaysia_news)
mt5_analyst.run = lambda p, player=None, **k: asked_mt5.append(p) or ""
F.next_prayer = F.unread_count = F.weather_now = lambda: None
F.malaysia_news = lambda: []
s = F.snapshot()
mt5_analyst.run, F.next_prayer, F.unread_count, F.weather_now, F.malaysia_news = keep
check("feed_without_gold", "gold" not in s and not asked_mt5, (s, asked_mt5))

# ── the today card shows only what is known ───────────────────────────────────
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)
from gui.kl_layout import KLChips, KLHello, KLToday, hhmm_12, role_text
check("hhmm_12", hhmm_12("16:36") == "4:36 PM" and hhmm_12("05:58") == "5:58 AM")
card = KLToday()
waiting = card.rows()
check("today_waiting_before_facts", all(v for _n, v in waiting.values()), waiting)
card.set_facts({"prayer": ("Asar", "16:36"), "email": 3,
                "weather": {"temp": 29, "rain": 60}, "news": []})
rows = card.rows()
check("today_prayer", rows["prayer"] == ("Asar", "4:36 PM"), rows)
check("today_email", "3" in rows["email"][1], rows)
check("today_has_no_gold", "gold" not in rows and "XAUUSD" not in str(rows), rows)
check("today_weather", "29" in rows["weather"][1] and "60" in rows["weather"][1], rows)
card.set_facts({"prayer": None, "email": None, "weather": None, "at": 1})
rows = card.rows()
check("today_unknown_is_dash_not_made_up", rows["weather"][1] == "—" and rows["email"][1] == "—", rows)
chips = KLChips()
got = []
chips.asked.connect(got.append)
chips._buttons[1][1].click()
check("chip_asks_its_words", got == [chips.texts()[1]] and got[0], got)
hello = KLHello("Limah", "Pak Abu")
role, hi, when = hello.lines()
check("hello_says_assistant", "Limah" in role and "Pak Abu" in role, role)
check("hello_greets_user", "Pak Abu" in hi, hi)
check("role_without_user", "Limah" in role_text("Limah", ""))

# chat: a status note said again moves down instead of piling up
from gui.rumah import ChatView
cv = ChatView("Limah")
for line in ("Limah online.", "No microphone found.", "Limah online.", "No microphone found.", "Resting."):
    cv.add_line(line)
check("chat_repeat_notes_once", cv.kinds() == ["sys", "sys", "sys"], cv.kinds())
cv.add_line("You: hi"); cv.add_line("Limah: hello"); cv.add_line("Limah online.")
check("chat_note_after_talk_kept", cv.kinds()[-1] == "sys" and len(cv.kinds()) == 6, cv.kinds())

# scene: tags and names under a card are left out
from PyQt6.QtCore import QRect
from gui.kl_scene import KLScene
sc = KLScene(); sc.resize(1180, 800)
sc.set_avoid([QRect(0, 0, 1180, 800)])
check("scene_covered_everywhere", sc._covered(100, 100, 40, 20))
sc.set_avoid([])
check("scene_clear_without_cards", not sc._covered(100, 100, 40, 20))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}", flush=True)
os._exit(1 if fails else 0)
