"""Grympha plugin: reads the trading bot's database, read-only.

    python tools/test_grympha.py

Builds a small fake Grympha folder in a temp dir: no MT5, no real bot, nothing traded.
"""
import json, os, sqlite3, sys, tempfile, time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:500]))
    if not ok: fails += 1

ATH = ZoneInfo("Europe/Athens")
NOW = time.time()
DAY0 = datetime.fromtimestamp(NOW, ATH).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
SCOPE = "real-scope"

tmp = Path(tempfile.mkdtemp())
db = sqlite3.connect(tmp / "dashboard.sqlite3")
db.executescript("""
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE trade_reviews (key TEXT PRIMARY KEY, account_scope TEXT, strategy TEXT, symbol TEXT,
  source_updated REAL, closed_epoch REAL, payload TEXT);
CREATE TABLE trade_loss_reasons (key TEXT PRIMARY KEY, account_scope TEXT, strategy TEXT, symbol TEXT,
  closed_epoch REAL, notified INTEGER, payload TEXT);
CREATE TABLE live_test_agents (id TEXT PRIMARY KEY, strategy_id TEXT, symbol TEXT, config_id TEXT,
  config TEXT, status TEXT, state TEXT, updated REAL);
CREATE TABLE live_test_trades (trade_id TEXT PRIMARY KEY, agent_id TEXT, closed_epoch REAL, payload TEXT);
CREATE TABLE quant_history (agent_id TEXT, days INTEGER, strategy_id TEXT, symbol TEXT, config_id TEXT,
  setup TEXT, start REAL, end REAL, created REAL, verdict TEXT, stats TEXT, PRIMARY KEY (agent_id, days));
""")
meta = {
    "trade_review_scope": SCOPE,
    "trading_switch": {"off": False, "admin_off": False},
    "daily_target_state": {"target": 50.0, "loss": 250.0, "hit": False, "realised": 30.0,
                           "floating": -5.5, "total": 24.5, "currency": "USD"},
    "mt5_positions": {"updated_epoch": NOW, "error": None, "positions": [
        {"symbol": "XAUUSD", "side": "BUY", "volume": 0.04, "entry": 4300.1, "stop_loss": 4290.0,
         "take_profit": 4330.0, "profit": -5.5, "attribution": "CONFLUENCE"}]},
    "heartbeat": NOW - 10,
    "system_health": {"components": {"BBMA Scanner": {"status": "HEALTHY"},
                                     "CONFLUENCE Executor": {"status": "ERROR"}}},
    "vip_signals": [{"id": 9, "epoch": NOW - 600, "side": "SELL", "lo": 4300, "hi": 4310,
                     "sl": 4317, "tps": [4290, 4285, 4280]}],
    "mt5_account": {"login": 12345678, "server": "Secret-Server"},
}
db.executemany("INSERT INTO meta VALUES (?,?)", [(k, json.dumps(v)) for k, v in meta.items()])
rev = [("a", SCOPE, "CONFLUENCE", "XAUUSD", DAY0 + 3600, 40.0, 1.2),
       ("b", SCOPE, "BBMA", "GBPJPY", DAY0 + 7200, -10.0, -0.5),
       ("c", SCOPE, "BBMA", "EURUSD", DAY0 - 3600, -20.0, -1.0),        # yesterday
       ("d", "demo-scope", "BBMA", "EURUSD", DAY0 + 60, 999.0, 9.0),
       ("e", SCOPE, "AGENT:" + __import__("hashlib").sha1(b"B6_GUIDE|XAUUSD|2").hexdigest()[:8], "XAUUSD",
        DAY0 - 7200, 5.0, 0.5)]                                           # yesterday, a live-traded agent    # other account: never counted
db.executemany("INSERT INTO trade_reviews VALUES (?,?,?,?,?,?,?)",
               [(k, s, st, sy, t, t, json.dumps({"realised": usd, "realised_r_estimate": r, "side": "BUY"}))
                for k, s, st, sy, t, usd, r in rev])
db.execute("INSERT INTO trade_loss_reasons VALUES (?,?,?,?,?,?,?)",
           ("b", SCOPE, "BBMA", "GBPJPY", DAY0 + 7200, 1,
            json.dumps({"label": "WRONG_DIRECTION", "reason": "Price went against the H4 trend", "realised": -10.0})))
agents = [("VIP_CLONE|XAUUSD|1", "VIP_CLONE", "XAUUSD", "RUNNING"),
          ("B6_GUIDE|XAUUSD|2", "B6_GUIDE", "XAUUSD", "RUNNING"),
          ("IFVG|BTCUSD|3", "INVERSE_FVG_RETEST", "BTCUSD", "PAUSED")]
db.executemany("INSERT INTO live_test_agents VALUES (?,?,?,?,?,?,?,?)",
               [(i, s, sy, "c", "{}", st, "{}", NOW) for i, s, sy, st in agents])
lt = [("t1", "VIP_CLONE|XAUUSD|1", 1.5), ("t2", "VIP_CLONE|XAUUSD|1", -1.0),
      ("t3", "B6_GUIDE|XAUUSD|2", 4.0), ("t4", "IFVG|BTCUSD|3", -3.0),
      ("old", "B6_GUIDE|XAUUSD|2", 50.0)]
for tid, aid, r in lt:
    when = NOW - (20 * 86400 if tid == "old" else 3600)
    db.execute("INSERT INTO live_test_trades VALUES (?,?,?,?)", (tid, aid, when, json.dumps({"pnl_r": r})))
db.commit(); db.close()
(tmp / "reports" / "daily_pack").mkdir(parents=True)
os.environ["GRYMPHA_DIR"] = str(tmp)
before = (tmp / "dashboard.sqlite3").stat().st_mtime_ns

import plugins.grympha as G
run = lambda **p: G.run(p)

out = run(action="trades", period="today")
check("today_counts_two_real_trades", "2 trades" in out, out)
check("today_net_usd", "+30.00" in out, out)
check("today_skips_other_account", "999" not in out, out)
check("today_names_strategies", "Confluence" in out and "BBMA" in out, out)
out = run(action="trades", period="yesterday")
check("yesterday_two_trades", "2 trades" in out and "-15.00" in out, out)
check("agent_trade_named", "B6 guide agent XAUUSD +5.00" in out, out)

out = run(action="open")
check("open_lists_position", "XAUUSD" in out and "BUY" in out and "-5.50" in out, out)

out = run(action="status")
check("status_trading_on", "trading is on" in out.lower(), out)
check("status_target", "50" in out and "24.50" in out, out)
check("status_health_flags_error", "CONFLUENCE Executor" in out, out)
check("status_never_leaks_account", "12345678" not in out and "Secret-Server" not in out, out)

out = run(action="agents", period="week")
check("agents_best_first", out.find("B6 guide") < out.find("VIP clone") < out.find("Inverse FVG retest"), out)
check("agents_week_skips_old", "+4.0R" in out and "54" not in out, out)
out = run(action="agents", name="vip clone")
check("one_agent", "VIP clone" in out and "2 trades" in out and "+0.5R" in out and "B6" not in out, out)
out = run(action="agents", name="nothing like this")
check("unknown_agent_says_so", "no agent" in out.lower(), out)

out = run(action="vip")
check("vip_latest", "SELL" in out and "4300" in out and "4317" in out, out)

out = run(action="losses", period="today")
check("losses_reason", "GBPJPY" in out and "against the H4 trend" in out, out)

# analysis jobs: fake runner, no real process
calls = []
def fake_spawn(cmd, cwd, timeout):
    calls.append(cmd)
    if "daily_pack.py" in cmd[-1]:
        (tmp / "reports" / "daily_pack" / "latest.md").write_text("# Daily pack\nAll good.", encoding="utf-8")
    return 0, "done"
G._spawn = fake_spawn
shown = []
class Player:
    def show_content(self, title, text): shown.append((title, text))
    def write_log(self, text): pass
out = G.run({"action": "report"}, player=Player())
check("report_starts", "started" in out.lower() or "running" in out.lower(), out)
G._last_thread.join(5)
check("report_runs_daily_pack", calls and calls[-1][-1].endswith("daily_pack.py"), calls)
check("report_shown", shown and "All good." in shown[-1][1], shown)

out = G.run({"action": "quant", "name": "vip clone", "days": 9999}, player=Player())
G._last_thread.join(5)
check("quant_runs_registered_strategy", calls[-1][2:5] == ["--registered", "--strategies", "VIP_CLONE"], calls[-1])
check("quant_caps_days", "365" in calls[-1], calls[-1])
out = run(action="quant", name="nothing like this")
check("quant_unknown_strategy", "no agent" in out.lower(), out)
n_calls = len(calls)
out = run(action="quant")
check("quant_no_name_asks_which", "which" in out.lower() and "none" not in out.lower()
      and len(calls) == n_calls, out)

os.environ["GRYMPHA_DIR"] = str(tmp / "missing")
out = run(action="trades", period="today")
check("missing_folder_never_raises", "can't find" in out.lower() or "cannot find" in out.lower(), out)
os.environ["GRYMPHA_DIR"] = str(tmp)

check("database_untouched", (tmp / "dashboard.sqlite3").stat().st_mtime_ns == before)
src = (ROOT / "plugins" / "grympha.py").read_text(encoding="utf-8")
for bad in ("order_send", "INSERT", "UPDATE ", "DELETE", "positions_close", "trading_switch.set"):
    check(f"source_never_{bad.strip().lower()}", bad not in src)
check("opens_read_only", "mode=ro" in src)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
