"""
Grympha — read-only reports from the user's Grympha trading bot (its dashboard database).

READ-ONLY BY DESIGN
    The database is opened with SQLite's mode=ro: nothing here can change a setting, press
    Start / Pause / Trade live / Close all, or touch a trade. Never extend it to. A voice
    assistant hears through speech recognition; a misheard word on a real account is not a
    risk worth any convenience.

Actions
    trades    real closed trades (today / yesterday / week): count, wins, net USD, per strategy
    open      open positions on the real account
    status    trading on/off, today's total vs the daily target, bot health
    agents    Live Test agents ranked by R (week by default), or one agent by name
    vip       the last post the VIP channel tracker logged
    losses    the bot's own loss reasons for closed losing trades
    report    runs Grympha's daily report (daily_pack.py) in the background, shows it when done
    quant     runs a Quant replay of one strategy's Live Test agents (simulated, no orders)

The Grympha folder: environment variable GRYMPHA_DIR, default below.
"""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_DIR = r"D:\Grock AI Bot\Grympha Trading Desk"
SERVER_TZ = ZoneInfo("Europe/Athens")       # the broker day starts at server midnight
MYT = ZoneInfo("Asia/Kuala_Lumpur")
KEEP = {"VIP", "BBMA", "ORB", "B6", "IFVG", "FVG", "BTC", "XAU", "CRT", "AMD", "OB", "SNR", "EW", "CMS",
        "SSR", "NY", "RSI", "H1", "H4", "M1", "M5", "M15", "M30", "PO3", "SR", "D1"}
QUIET = {"HEALTHY", "IDLE", "OBSERVING", "OK"}

PLUGIN = {
    "name": "grympha",
    "description": (
        "Read-only reports from the user's Grympha trading bot: today's / yesterday's / this week's real "
        "trades and profit, open trades, whether trading is on, the daily target, bot health, Live Test "
        "agent results (best and worst, or one agent such as 'VIP clone'), the latest VIP channel signal, "
        "why trades lost, and running Grympha's daily report or a Quant backtest of one strategy. Use for "
        "any question about 'Grympha', 'the bot', 'my trades', 'Live Test' or 'agents'. It CANNOT trade, "
        "close trades, switch trading on/off or change settings — if asked, say the user must do it in "
        "the Grympha dashboard. For live market prices or chart analysis use mt5_analyst instead."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING",
                       "enum": ["trades", "open", "status", "agents", "vip", "losses", "report", "quant"]},
            "period": {"type": "STRING", "enum": ["today", "yesterday", "week"],
                       "description": "For trades, losses and agents (default today; agents default week)"},
            "name": {"type": "STRING", "description": "An agent or strategy name, e.g. 'VIP clone', 'B6 guide'"},
            "days": {"type": "INTEGER", "description": "Quant: how many days of history (default 30, max 365)"},
        },
        "required": ["action"],
    },
}

_lock = threading.Lock()
_last_thread = None


def _root():
    return Path(os.environ.get("GRYMPHA_DIR") or DEFAULT_DIR)


def _db():
    path = _root() / "dashboard.sqlite3"
    if not path.exists():
        raise FileNotFoundError(f"I can't find the Grympha database at {path}.")
    con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def _meta(con, key, default=None):
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def _pretty(strategy_id):
    words = str(strategy_id).replace("|", " ").split("_")
    out = [w if w in KEEP else w.lower() for w in words]
    if out and out[0] not in KEEP:
        out[0] = out[0].capitalize()
    return " ".join(out)


def _names(con):
    """Real trades from a live-traded Live Test agent are stored as AGENT:<sha1(agent id)[:8]>."""
    out = {}
    for row in con.execute("SELECT id, strategy_id FROM live_test_agents"):
        out["agent:" + hashlib.sha1(row["id"].encode()).hexdigest()[:8]] = _pretty(row["strategy_id"]) + " agent"
    return out


def _strategy(names, raw):
    return names.get(str(raw).lower()) or _pretty(raw)


def _window(period, now=None):
    now = time.time() if now is None else now
    day0 = datetime.fromtimestamp(now, SERVER_TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    if period == "yesterday":
        return day0 - 86400, day0, "Yesterday"
    if period == "week":
        return now - 7 * 86400, now + 1, "This week"
    return day0, now + 1, "Today"


def _usd(v):
    return f"{v:+,.2f}"


def _num(v):
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


# ── read-only reports ────────────────────────────────────────────────────────
def _trades(con, period):
    a, b, label = _window(period)
    scope = _meta(con, "trade_review_scope")
    rows = con.execute("SELECT strategy, symbol, payload FROM trade_reviews WHERE account_scope=? "
                       "AND closed_epoch>=? AND closed_epoch<? ORDER BY closed_epoch", (scope, a, b)).fetchall()
    if not rows:
        return f"{label}: no real trades closed."
    names = _names(con)
    by = defaultdict(lambda: [0, 0.0])
    net, wins, r = 0.0, 0, 0.0
    for row in rows:
        p = json.loads(row["payload"])
        usd = float(p.get("realised") or 0)
        net += usd; wins += usd > 0; r += float(p.get("realised_r_estimate") or 0)
        k = f"{_strategy(names, row['strategy'])} {row['symbol']}"
        by[k][0] += 1; by[k][1] += usd
    n = len(rows)
    parts = [f"{k} {_usd(v[1])}" + (f" ({v[0]} trades)" if v[0] > 1 else "")
             for k, v in sorted(by.items(), key=lambda x: -x[1][1])]
    return (f"{label}: {n} trade{'s' if n != 1 else ''} closed, {wins} win{'s' if wins != 1 else ''}, "
            f"net {_usd(net)} USD ({r:+.1f}R). " + ", ".join(parts) + ".")


def _open(con):
    snap = _meta(con, "mt5_positions") or {}
    pos = snap.get("positions") or []
    if snap.get("error"):
        return f"Open trades unknown: {snap['error']}"
    if not pos:
        return "No open trades."
    total = sum(float(p.get("profit") or 0) for p in pos)
    lines = [f"{p.get('symbol')} {p.get('side')} {_num(p.get('volume'))} from {_num(p.get('entry'))}, "
             f"stop {_num(p.get('stop_loss'))}, target {_num(p.get('take_profit'))}, "
             f"{_usd(float(p.get('profit') or 0))} ({_pretty(p.get('attribution') or 'manual')})" for p in pos]
    return f"{len(pos)} open trade{'s' if len(pos) != 1 else ''}, floating {_usd(total)} USD: " + "; ".join(lines) + "."


def _status(con):
    sw = _meta(con, "trading_switch") or {}
    if sw.get("admin_off"):
        out = ["Trading is OFF (switched off by Admin)."]
    elif sw.get("off"):
        out = ["Trading is OFF."]
    else:
        out = ["Trading is on."]
    t = _meta(con, "daily_target_state") or {}
    if t:
        out.append(f"Today {_usd(float(t.get('total') or 0))} USD (closed {_usd(float(t.get('realised') or 0))}, "
                   f"open {_usd(float(t.get('floating') or 0))}); daily target {_num(t.get('target'))}, "
                   f"loss limit {_num(t.get('loss'))}" + (", target reached." if t.get("hit") else "."))
    beat = _meta(con, "heartbeat")
    if isinstance(beat, (int, float)):
        age = time.time() - beat
        out.append(f"Bot updated {int(age)} seconds ago." if age < 120 else
                   f"The bot has not updated for {int(age // 60)} minutes; it may be stopped.")
    comps = (_meta(con, "system_health") or {}).get("components") or {}
    bad = [f"{k} {v.get('status') if isinstance(v, dict) else v}" for k, v in comps.items()
           if (v.get("status") if isinstance(v, dict) else v) not in QUIET]
    out.append("Problems: " + ", ".join(bad) + "." if bad else "All parts healthy.")
    return " ".join(out)


def _match(con, name):
    words = [w for w in str(name or "").lower().replace("_", " ").split() if w]
    found = []
    for row in con.execute("SELECT id, strategy_id, symbol FROM live_test_agents"):
        hay = f"{_pretty(row['strategy_id'])} {row['strategy_id'].replace('_', ' ')} {row['symbol']}".lower()
        if words and all(w in hay for w in words):
            found.append(row)
    return found


def _agents(con, period, name=None):
    a, b, label = _window(period or "week")
    agents = {r["id"]: r for r in (_match(con, name) if name else con.execute("SELECT * FROM live_test_agents"))}
    if name and not agents:
        return f"No agent called '{name}' in Live Test."
    by = defaultdict(lambda: [0, 0.0, 0])
    for row in con.execute("SELECT agent_id, payload FROM live_test_trades WHERE closed_epoch>=? AND closed_epoch<?",
                           (a, b)):
        ag = agents.get(row["agent_id"])
        if not ag:
            continue
        r = float(json.loads(row["payload"]).get("pnl_r") or 0)
        k = f"{_pretty(ag['strategy_id'])} {ag['symbol']}"
        by[k][0] += 1; by[k][1] += r; by[k][2] += r > 0
    if not by:
        return f"{label}: no Live Test trades" + (f" for {name}." if name else ".")
    ranked = sorted(by.items(), key=lambda x: -x[1][1])
    say = lambda k, v: f"{k} {v[1]:+.1f}R ({v[0]} trade{'s' if v[0] != 1 else ''}, {v[2]} win{'s' if v[2] != 1 else ''})"
    if name or len(ranked) <= 6:
        return f"{label} in Live Test: " + "; ".join(say(k, v) for k, v in ranked) + "."
    total = sum(v[1] for _k, v in ranked)
    return (f"{label} in Live Test: {len(ranked)} agents traded, total {total:+.1f}R. Best: "
            + "; ".join(say(k, v) for k, v in ranked[:3]) + ". Worst: "
            + "; ".join(say(k, v) for k, v in ranked[-3:][::-1]) + ".")


def _vip(con):
    posts = _meta(con, "vip_signals") or []
    if not posts:
        return "No VIP signal logged yet."
    p = posts[-1]
    ago = max(0, int((time.time() - float(p.get("epoch") or 0)) // 60))
    when = datetime.fromtimestamp(float(p.get("epoch") or 0), MYT).strftime("%d %b %I:%M %p MYT")
    tps = "/".join(_num(x) for x in p.get("tps") or [])
    return (f"Last VIP post {when} ({ago} min ago): {p.get('side')} {_num(p.get('lo'))}-{_num(p.get('hi'))}, "
            f"stop {_num(p.get('sl'))}, targets {tps}. Paper only.")


def _losses(con, period):
    a, b, label = _window(period)
    scope = _meta(con, "trade_review_scope")
    rows = con.execute("SELECT strategy, symbol, payload FROM trade_loss_reasons WHERE account_scope=? "
                       "AND closed_epoch>=? AND closed_epoch<? ORDER BY closed_epoch", (scope, a, b)).fetchall()
    if not rows:
        return f"{label}: no loss reasons yet (each losing trade is labelled about 4 hours after it closes)."
    names, out, kinds = _names(con), [], defaultdict(int)
    for row in rows:
        p = json.loads(row["payload"])
        kinds[str(p.get("label") or p.get("reason") or "other").replace("_", " ").lower()] += 1
        why = p.get("reason") if isinstance(p.get("reason"), str) and " " in p.get("reason") else None
        why = why or p.get("detail") or str(p.get("label") or p.get("reason") or "no reason").replace("_", " ").lower()
        out.append(f"{row['symbol']} {_strategy(names, row['strategy'])} {_usd(float(p.get('realised') or 0))}: {why}")
    head = f"{label}, {len(rows)} loss{'es' if len(rows) != 1 else ''}"
    if len(out) > 5:       # too long to speak: the mix, then the latest five
        mix = ", ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda x: -x[1]))
        return f"{head}. By reason: {mix}. Latest five: " + "; ".join(out[-5:]) + "."
    return f"{head}: " + "; ".join(out) + "."


# ── background analysis (Grympha's own read-only tools) ─────────────────────
def _spawn(cmd, cwd, timeout):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=flags)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _python():
    exe = _root() / ".venv" / "Scripts" / "python.exe"
    return str(exe) if exe.exists() else sys.executable


def _show(player, title, text):
    for call in (lambda: player.show_content(title, text), lambda: player.write_log(f"Grympha: {title}")):
        try:
            if player:
                call()
        except Exception:
            pass


def _background(title, cmd, timeout, finish, player):
    global _last_thread

    def work():
        try:
            code, out = _spawn(cmd, str(_root()), timeout)
            text = finish(code, out)
        except Exception as e:
            text = f"{title} failed: {e}"
        finally:
            _lock.release()
        _show(player, title, text)

    if not _lock.acquire(blocking=False):
        return "A Grympha analysis is already running; I'll show it when it's done."
    _last_thread = threading.Thread(target=work, name="grympha-job", daemon=True)
    _last_thread.start()
    return None


def _report(player):
    def finish(code, out):
        md = _root() / "reports" / "daily_pack" / "latest.md"
        if code != 0 or not md.exists():
            return f"The daily report failed (exit {code}):\n" + out[-1500:]
        return md.read_text(encoding="utf-8", errors="replace")
    busy = _background("Grympha daily report", [_python(), "daily_pack.py"], 300, finish, player)
    return busy or "Started Grympha's daily report; it will show on screen in about a minute."


def _quant(con, name, days, player):
    if not str(name or "").strip():
        return "Which strategy should I backtest? Name a Live Test agent, for example 'VIP clone' or 'B6 guide'."
    found = _match(con, name)
    sids = sorted({r["strategy_id"] for r in found})
    if not sids:
        return f"No agent called '{name}' in Live Test to backtest."
    sid = sids[0]
    days = max(1, min(365, int(days or 30)))
    start = time.time()

    def finish(code, out):
        try:
            con2 = _db()
            rows = con2.execute("SELECT symbol, verdict, stats FROM quant_history WHERE strategy_id=? AND days=? "
                                "AND created>=?", (sid, days, start - 5)).fetchall()
            con2.close()
        except Exception:
            rows = []
        if not rows:
            return f"Quant {_pretty(sid)} {days} days finished (exit {code}) with no saved result:\n" + out[-1500:]
        lines = []
        for r in rows:
            s = json.loads(r["stats"] or "{}")
            lines.append(f"{_pretty(sid)} {r['symbol']}: {s.get('trades', 0)} trades, net {float(s.get('net_r') or 0):+.1f}R, "
                         f"win rate {float(s.get('win_rate') or 0):.0f}%, verdict {r['verdict']}")
        return f"Quant replay, last {days} days (simulated, not trading advice):\n" + "\n".join(lines)

    cmd = [_python(), "quant_agent.py", "--registered", "--strategies", sid, "--days", str(days)]
    busy = _background(f"Grympha Quant: {_pretty(sid)}", cmd, 4 * 3600, finish, player)
    return busy or (f"Started a Quant replay of {_pretty(sid)} over {days} days. It can take several minutes; "
                    "I'll show the result on screen.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "status").lower()
    period = str(p.get("period") or "").lower() or None
    try:
        con = _db()
    except Exception as e:
        return str(e) if isinstance(e, FileNotFoundError) else f"I can't read the Grympha database: {e}"
    try:
        if action == "trades":
            return _trades(con, period or "today")
        if action == "open":
            return _open(con)
        if action == "agents":
            return _agents(con, period, p.get("name"))
        if action == "vip":
            return _vip(con)
        if action == "losses":
            return _losses(con, period or "today")
        if action == "report":
            return _report(player)
        if action == "quant":
            return _quant(con, p.get("name"), p.get("days"), player)
        return _status(con)
    except Exception as e:
        return f"Grympha report failed: {e}"
    finally:
        con.close()
