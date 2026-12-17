"""Gold news alert, end-of-day trading report, morning briefing (core/trading_day).

    python tools/test_trading_day.py
Fakes only: no network, no MT5, no writes outside a temp folder.
"""
import json, os, sys, tempfile, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:400]))
    if not ok: fails += 1

try:
    from core import trading_day as td
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED", flush=True); os._exit(1)

tmp = Path(tempfile.mkdtemp())
td.DATA_DIR = tmp
NOW = datetime(2026, 12, 18, 21, 5, tzinfo=timezone(timedelta(hours=8))).timestamp()   # Fri 21:05 MYT

def ev(title, minutes, country="USD", impact="High", forecast="0.2%", previous="0.3%"):
    t = datetime.fromtimestamp(NOW + minutes * 60, timezone(timedelta(hours=-5)))
    return {"title": title, "country": country, "date": t.isoformat(), "impact": impact,
            "forecast": forecast, "previous": previous}

FEED = [ev("Non-Farm Employment Change", 25), ev("Unemployment Rate", 25),
        ev("Average Hourly Earnings", 90), ev("CPI y/y", 25, country="EUR"),
        ev("Crude Oil Inventories", 20, impact="Medium"), ev("Old news", -60)]

# ── calendar: fetched, cached, re-used ──────────────────────────────────────
calls = []
def fetch(url):
    calls.append(url); return json.dumps(FEED).encode()
evs = td.calendar(fetch=fetch, now=NOW)
check("calendar_parses_times", len(evs) == 6 and all("ts" in e for e in evs), evs[:1])
td.calendar(fetch=fetch, now=NOW + 600)
check("calendar_cached", len(calls) == 1, calls)
td.calendar(fetch=fetch, now=NOW + 5 * 3600)
check("calendar_refreshed_later", len(calls) == 2, calls)
def broken(url): raise OSError("offline")
check("calendar_offline_uses_cache", len(td.calendar(fetch=broken, now=NOW + 12 * 3600)) == 6)

gold = td.gold_events(evs, NOW - 3600, NOW + 86400)
check("gold_events_usd_high_only", [e["title"] for e in gold] ==
      ["Old news", "Non-Farm Employment Change", "Unemployment Rate", "Average Hourly Earnings"],
      [e["title"] for e in gold])

# ── alerts: 30 minutes ahead, once per event ────────────────────────────────
msg = td.check_news_alert(events=evs, now=NOW, lead_minutes=30)
check("alert_for_events_in_30_min", msg and "Non-Farm" in msg["text"] and "Unemployment" in msg["text"], msg)
check("alert_skips_far_and_other", msg and "Hourly" not in msg["text"] and "CPI" not in msg["text"]
      and "Crude" not in msg["text"], msg)
check("alert_shows_local_time", msg and "21:30" in msg["text"], msg)
check("alert_has_forecast", msg and "0.2%" in msg["text"], msg)
check("alert_only_once", td.check_news_alert(events=evs, now=NOW + 300, lead_minutes=30) is None)
later = td.check_news_alert(events=evs, now=NOW + 65 * 60, lead_minutes=30)
check("next_event_alerts_later", later and "Hourly" in later["text"], later)
check("speech_instruction_present", msg and msg.get("say") and "gold" in msg["say"].lower(), msg)

# ── daily report ────────────────────────────────────────────────────────────
class FakeMT5:
    def read(self, since_ts, until_ts):
        day = 86400
        deals = [  # (close time UTC epoch, symbol, net)
            (NOW - 2 * 3600, "XAUUSD", 40.0), (NOW - 3 * 3600, "XAUUSD", -15.0),
            (NOW - 5 * 3600, "GBPJPY", 10.0),
            (NOW - day - 3600, "XAUUSD", -20.0),            # yesterday
        ]
        return {"balance": 3000.0, "equity": 3012.5, "currency": "USD",
                "open": [("XAUUSD", "BUY", 0.02, 12.5)],
                "deals": [d for d in deals if since_ts <= d[0] < until_ts]}
rep = td.daily_report(source=FakeMT5(), now=NOW)
t = rep["text"]
check("report_counts_today", "3 trades" in t and "+35.00" in t, t)
check("report_win_rate", "67%" in t, t)
check("report_vs_yesterday", "-20.00" in t, t)
check("report_by_symbol", "XAUUSD" in t and "GBPJPY" in t, t)
check("report_open_positions", "BUY XAUUSD" in t, t)
jr = tmp / "journal" / "2026-12-18.md"
check("journal_saved", jr.exists() and "+35.00" in jr.read_text(encoding="utf-8"), list(tmp.rglob("*")))
check("report_not_advice", "not financial advice" in t.lower(), t)
empty = td.daily_report(source=type("E", (), {"read": lambda s, a, b: {"balance": 1, "equity": 1,
        "currency": "USD", "open": [], "deals": []}})(), now=NOW)
check("report_no_trades_ok", "No closed trades" in empty["text"], empty["text"])
def mt5_down(*a): raise RuntimeError("MT5 not open")
bad = td.daily_report(source=type("B", (), {"read": mt5_down})(), now=NOW)
check("report_mt5_down_says_so", "MT5 not open" in bad["text"], bad)

# ── morning briefing ────────────────────────────────────────────────────────
parts = {"prayer": lambda c: "Subuh 05:58, Zohor 13:12", "weather": lambda c: "26°C, rain later",
         "gold": lambda: "XAUUSD 3644, H4 downtrend", "account": lambda: "Balance 3,000 USD, 1 open"}
mb = td.morning_brief(city="Shah Alam", events=evs, now=NOW - 12 * 3600, parts=parts)
check("brief_has_all_parts", all(x in mb["text"] for x in ("Subuh", "26°C", "XAUUSD", "Balance", "Non-Farm")), mb["text"])
parts["weather"] = mt5_down
mb2 = td.morning_brief(city="Shah Alam", events=evs, now=NOW - 12 * 3600, parts=parts)
check("brief_survives_failed_part", "Subuh" in mb2["text"] and "XAUUSD" in mb2["text"], mb2["text"])
check("brief_say_instruction", "briefing" in mb["say"].lower())

# ── routines: seeded, and they run with no voice connected ──────────────────
from core.routines import desktop
from core.routines.engine import RoutineEngine
class Host:
    def __init__(s): s.ran = []
    def ready(s): return False
    def idle_seconds(s): return 9999
    def say(s, t): pass
    def prompt(s, t): pass
    def builtin(s, n, o): s.ran.append(n)
    def log(s, t): pass
h = Host()
eng = RoutineEngine(tmp / "r.json", h, log=lambda m: None, autostart=False)
desktop.ensure_trading_routines(eng)
names = {r.get("builtin"): r for r in eng.list()}
check("three_routines_added", {"gold_news", "trading_report", "morning_brief"} <= set(names), list(names))
desktop.ensure_trading_routines(eng)
check("not_added_twice", sum(1 for r in eng.list() if r.get("builtin") == "gold_news") == 1)
r = names["gold_news"]
eng.update(r["id"]) if False else None
with eng._lock:
    eng._find(r["id"])["next_ts"] = time.time() - 30
eng.tick()
check("runs_without_voice", "gold_news" in h.ran, h.ran)

src = (ROOT / "main.py").read_text(encoding="utf-8")
check("main_dispatches", all(f'"{n}"' in src for n in ("gold_news", "trading_report", "morning_brief")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
