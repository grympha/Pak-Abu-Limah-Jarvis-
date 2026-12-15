"""Live MT5 numbers go with every market question to ChatGPT or Claude.

    python tools/test_mt5_snapshot.py

Uses a fake MetaTrader5 module: no terminal, no account, nothing traded.
"""
import os, sys, time, types
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass
import numpy as np

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:400]))
    if not ok: fails += 1

# ── fake MetaTrader5 ─────────────────────────────────────────────────────────
calls = []
fake = types.ModuleType("MetaTrader5")
for i, code in enumerate(("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1")):
    setattr(fake, f"TIMEFRAME_{code}", 100 + i)
fake.initialize = lambda *a, **k: True
fake.shutdown = lambda: None
fake.last_error = lambda: (1, "ok")
fake.symbols_get = lambda: [types.SimpleNamespace(name="XAUUSD"), types.SimpleNamespace(name="EURUSD")]
fake.symbol_select = lambda *a: True
fake.symbol_info = lambda s: types.SimpleNamespace(digits=2, point=0.01)
fake.symbol_info_tick = lambda s: types.SimpleNamespace(bid=2650.10, ask=2650.40, time=1_765_800_000)
fake.positions_get = lambda **k: (types.SimpleNamespace(type=0, volume=0.04, price_open=2640.0, sl=2630.0, tp=2670.0, profit=40.5),)
def rates(sym, tf, start, count):
    calls.append((sym, tf))
    n = count
    t = np.arange(n) * 900 + 1_765_000_000
    c = 2500 + np.cumsum(np.sin(np.arange(n) / 7.0) * 2 + 0.4)
    arr = np.zeros(n, dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8")])
    arr["time"], arr["close"], arr["open"] = t, c, c - 0.3
    arr["high"], arr["low"] = c + 2.0, c - 2.0
    return arr
fake.copy_rates_from_pos = rates
for bad in ("order_send", "order_check", "Buy", "Sell"):
    if hasattr(fake, bad): delattr(fake, bad)
sys.modules["MetaTrader5"] = fake

import plugins.mt5_analyst as M
try:
    snap = M.snapshot("gold")
    ok = True
except Exception as e:
    snap, ok = repr(e), False
check("snapshot_runs", ok, snap)
if ok:
    for word in ("XAUUSD", "bid 2650.10", "ask 2650.40", "H4", "H1", "M15", "EMA20", "EMA50", "EMA200",
                 "RSI", "MACD", "ATR", "last closed", "Support", "Resistance", "Open positions"):
        check(f"snapshot_has_{word.split()[0].lower()}", word in snap, snap[:1500])
    check("snapshot_reads_three_timeframes", {tf for _s, tf in calls} >= {fake.TIMEFRAME_H4, fake.TIMEFRAME_H1, fake.TIMEFRAME_M15}, calls)
    check("snapshot_says_read_only", "read-only" in snap.lower())
try:
    M.snapshot("nosuchthing"); check("snapshot_unknown_symbol_raises", False)
except Exception as e:
    check("snapshot_unknown_symbol_raises", "nosuchthing" in str(e), e)
src = (ROOT / "plugins/mt5_analyst.py").read_text(encoding="utf-8")
import re
check("mt5_still_read_only", not re.search(r"\.(order_send|order_check|positions?_close|order_modify)\s*\(", src))

# ── ask_ai attaches it ───────────────────────────────────────────────────────
import plugins.ask_ai as A
check("ask_ai_has_market_param", "market" in A.PLUGIN["parameters"]["properties"])
asked = []
A._ask = lambda s, q: (asked.append((s, q)), "analysis text")[1]
M.snapshot = lambda sym, *a, **k: f"LIVE MT5 DATA for {sym}: price 2650.10"
r = A.run({"action": "ask", "service": "chatgpt", "question": "Analyse with my Confluence strategy", "market": "gold"})
check("question_carries_live_data", asked and "LIVE MT5 DATA for gold" in asked[-1][1]
      and "Analyse with my Confluence strategy" in asked[-1][1], asked[-1:] )
check("question_forbids_invented_prices", asked and "only these numbers" in asked[-1][1].lower(), asked[-1:])
check("question_asks_disclaimer", asked and "not trading advice" in asked[-1][1].lower(), asked[-1:])

asked.clear()
def boom(*a, **k): raise RuntimeError("I couldn't connect to MetaTrader 5")
M.snapshot = boom
r = A.run({"action": "ask", "service": "claude", "question": "Analyse gold", "market": "gold"})
check("no_mt5_no_question", asked == [], asked)
check("no_mt5_says_why", "MetaTrader 5" in r, r)

logs, said = [], []
class P:
    def write_log(self, t): logs.append(t)
    def show_content(self, t, b): pass
    def request_say(self, t): said.append(t)
r = A.run({"action": "ask", "service": "chatgpt", "question": "Analyse gold", "market": "gold"}, player=P())
for _ in range(60):
    if said: break
    time.sleep(0.05)
check("no_mt5_background_says_why", said and "MetaTrader 5" in said[0] and asked == [], (said, asked))

M.snapshot = lambda sym, *a, **k: "LIVE MT5 DATA"
asked.clear()
A.run({"action": "ask", "service": "chatgpt", "question": "Explain inflation"})
check("no_market_no_data", asked and "LIVE MT5" not in asked[-1][1], asked)

prompt = (ROOT / "core/prompt.txt").read_text(encoding="utf-8")
check("prompt_says_use_market", "market=" in prompt and "mt5" in prompt.lower(), "")

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
