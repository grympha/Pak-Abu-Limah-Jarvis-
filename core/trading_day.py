"""core/trading_day.py - PAK ABU: the trader's day.

    gold news alert   warns ahead of high-impact USD news (NFP, CPI, FOMC...)
    daily report      today's closed trades from MT5 (read-only), saved as a journal
    morning briefing  prayer times, weather, gold, today's news, the account

Each returns {"title", "text", "say"}: `text` for the screen and the phone,
`say` an instruction for the voice. The routines engine decides when they run
(core/routines/desktop.py); main.py delivers them. Nothing here touches Qt,
and MT5 is only read: no order is ever sent, checked, closed or changed.

The calendar is the free weekly ForexFactory export, cached for a few hours -
the feed refuses clients that ask too often.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
DATA_DIR = _BASE / "reports" / "trading"           # git-ignored, private
CALENDAR_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
CALENDAR_MAX_AGE = 4 * 3600
DISCLAIMER = "Information only - not financial advice."

_lock = threading.Lock()


# ── small helpers ────────────────────────────────────────────────────────────
def _local(ts: float) -> datetime:
    return datetime.fromtimestamp(ts).astimezone()


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _http_get(url: str) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PakAbu)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


# ── the economic calendar ────────────────────────────────────────────────────
def _parse(raw) -> list[dict]:
    out = []
    for e in raw or []:
        try:
            ts = datetime.fromisoformat(str(e["date"])).timestamp()
        except Exception:
            continue
        out.append({**e, "ts": ts})
    out.sort(key=lambda e: e["ts"])
    return out


def calendar(fetch=None, now: float | None = None) -> list[dict]:
    """This week's events, each with `ts`. Cached; on a failed fetch the last
    copy is used. Returns [] when there has never been one."""
    now = time.time() if now is None else now
    path = DATA_DIR / "calendar.json"
    with _lock:
        cache = _read_json(path, {})
        fresh = now - float(cache.get("fetched", 0)) < CALENDAR_MAX_AGE
        if not fresh:
            try:
                raw = json.loads((fetch or _http_get)(CALENDAR_URL))
                cache = {"fetched": now, "events": raw}
                _write_json(path, cache)
            except Exception as e:
                print(f"[TradingDay] calendar fetch failed, using the saved copy: {e}")
        return _parse(cache.get("events"))


def gold_events(events: list[dict], start: float, end: float) -> list[dict]:
    """High-impact USD events between start and end - the ones that move gold."""
    return [e for e in events if e.get("country") == "USD" and e.get("impact") == "High"
            and start <= e["ts"] < end]


def _event_line(e: dict) -> str:
    bits = [f"{_local(e['ts']):%H:%M} {e.get('title', '?')}"]
    if e.get("forecast"):
        bits.append(f"forecast {e['forecast']}")
    if e.get("previous"):
        bits.append(f"previous {e['previous']}")
    return " - ".join(bits[:1]) + (f" ({', '.join(bits[1:])})" if len(bits) > 1 else "")


# ── 1. gold news alert ───────────────────────────────────────────────────────
def check_news_alert(events=None, now: float | None = None, lead_minutes: int = 30) -> dict | None:
    """Events starting within `lead_minutes` that were not announced yet, as
    one message; None when there is nothing new."""
    now = time.time() if now is None else now
    events = calendar(now=now) if events is None else events
    due = gold_events(events, now, now + lead_minutes * 60)
    if not due:
        return None
    path = DATA_DIR / "alerts_sent.json"
    with _lock:
        sent = {k: v for k, v in _read_json(path, {}).items() if v > now - 3 * 86400}
        new = [e for e in due if f"{e.get('title')}|{e['ts']:.0f}" not in sent]
        if not new:
            return None
        for e in new:
            sent[f"{e.get('title')}|{e['ts']:.0f}"] = e["ts"]
        _write_json(path, sent)
    mins = max(1, round((new[0]["ts"] - now) / 60))
    lines = [f"High-impact USD news in {mins} min - gold can move sharply:"]
    lines += [f"• {_event_line(e)}" for e in new]
    lines += ["", "Check your stops and open trades. " + DISCLAIMER]
    text = "\n".join(lines)
    names = ", ".join(e.get("title", "?") for e in new)
    say = (f"Gold news alert. In about {mins} minutes, at {_local(new[0]['ts']):%H:%M}: {names}. "
           "Warn the user in one or two short sentences, in their language, that gold may move "
           "sharply and to check their open trades. No trading advice.")
    return {"title": "Gold news alert", "text": text, "say": say}


# ── 2. end-of-day report ─────────────────────────────────────────────────────
class MT5Source:
    """Reads the account, open positions and closed deals. Read-only."""

    def read(self, since_ts: float, until_ts: float) -> dict:
        from plugins.mt5_analyst import _MT5
        with _MT5() as mt5:
            a = mt5.account_info()
            if a is None:
                raise RuntimeError("MT5 didn't return account details")
            # Deal times are the broker's clock written as if it were UTC.
            # Its offset, from a fresh tick; whole hours.
            offset = 0
            for sym in ("XAUUSD", "EURUSD"):
                tick = mt5.symbol_info_tick(sym)
                if tick and abs(tick.time - time.time()) < 15 * 3600:
                    offset = round((tick.time - time.time()) / 3600) * 3600
                    if abs(time.time() + offset - tick.time) < 1800:
                        break
            frm = datetime.fromtimestamp(since_ts + offset - 86400, timezone.utc)
            to = datetime.fromtimestamp(until_ts + offset + 86400, timezone.utc)
            deals = mt5.history_deals_get(frm, to) or []
            outs = {mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_INOUT, mt5.DEAL_ENTRY_OUT_BY}
            kinds = {mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL}
            closed = [(d.time - offset, d.symbol,
                       d.profit + d.swap + d.commission + getattr(d, "fee", 0.0))
                      for d in deals if d.entry in outs and d.type in kinds]
            pos = mt5.positions_get() or []
            open_ = [(p.symbol, "BUY" if p.type == 0 else "SELL", p.volume, p.profit + p.swap)
                     for p in pos]
        return {"balance": a.balance, "equity": a.equity, "currency": a.currency,
                "open": open_, "deals": [d for d in closed if since_ts <= d[0] < until_ts]}


def _stats(deals) -> tuple[float, int, int]:
    nets = [d[2] for d in deals]
    return sum(nets), sum(1 for n in nets if n > 0), len(nets)


def daily_report(source=None, now: float | None = None) -> dict:
    """Today (since local midnight) against yesterday, saved to the journal."""
    now = time.time() if now is None else now
    day0 = _local(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    src = source or MT5Source()
    try:
        data = src.read(day0 - 86400, now)
    except Exception as e:
        msg = f"I couldn't read MT5 for today's report: {e}"
        return {"title": "Trading report", "text": msg,
                "say": f"Tell the user, in their language: {msg}"}
    deals = data.get("deals") or []
    today = [d for d in deals if d[0] >= day0]
    yday = [d for d in deals if d[0] < day0]
    cur = data.get("currency", "")
    net, wins, n = _stats(today)
    ynet, _yw, yn = _stats(yday)
    date = _local(now).strftime("%Y-%m-%d")
    lines = [f"Trading report - {_local(now):%A %d %B %Y}", ""]
    if n:
        lines.append(f"Today: {n} trade{'s' if n != 1 else ''}, net {net:+,.2f} {cur}, "
                     f"win rate {wins / n * 100:.0f}% ({wins}W / {n - wins}L)")
        best, worst = max(d[2] for d in today), min(d[2] for d in today)
        lines.append(f"Best {best:+,.2f}   Worst {worst:+,.2f}")
        by: dict = {}
        for d in today:
            by.setdefault(d[1], []).append(d[2])
        lines += ["", "By symbol:"] + [f"  {s:<10} {sum(v):+10,.2f}   {len(v)} trades"
                                       for s, v in sorted(by.items(), key=lambda kv: -sum(kv[1]))]
    else:
        lines.append("No closed trades today.")
    lines.append(f"Yesterday: {yn} trades, net {ynet:+,.2f} {cur}")
    lines += ["", f"Balance {data.get('balance', 0):,.2f}   Equity {data.get('equity', 0):,.2f} {cur}"]
    open_ = data.get("open") or []
    if open_:
        lines.append("Open now:")
        lines += [f"  {side} {sym} {vol:.2f} lots  P/L {pl:+,.2f}" for sym, side, vol, pl in open_]
    else:
        lines.append("No open positions.")
    lines += ["", DISCLAIMER]
    text = "\n".join(lines)
    try:
        path = DATA_DIR / "journal" / f"{date}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("```\n" + text + "\n```\n", encoding="utf-8")
    except Exception as e:
        print(f"[TradingDay] journal not saved: {e}")
    summary = (f"{n} trades today, net {net:+,.2f} {cur}, win rate {wins / n * 100:.0f} percent"
               if n else "no closed trades today")
    say = (f"End-of-day trading report: {summary}; yesterday {ynet:+,.2f}; "
           f"{len(open_)} position(s) still open. Give the user this in two short sentences, "
           "in their language, calmly. No trading advice.")
    return {"title": "Trading report", "text": text, "say": say}


# ── 3. morning briefing ──────────────────────────────────────────────────────
def _city_from_memory() -> str:
    try:
        from memory.memory_manager import load_memory, _entry_value
        return str(_entry_value((load_memory().get("identity") or {}).get("city")) or "").strip()
    except Exception:
        return ""


def _real_parts() -> dict:
    def prayer(city):
        from plugins import malaysia
        return malaysia.run({"action": "prayer", "town": city}, player=None)

    def weather(city):
        from core.action_loader import discover_actions
        reg = discover_actions(_BASE / "actions", set(), lambda m: None)
        out = str(reg.run("weather_report", {"city": city}, {}))
        keep = [l for l in out.splitlines() if l.startswith(("NOW:", "TODAY:"))]
        return " ".join(keep) or out[:300]

    def gold():
        from plugins import mt5_analyst
        return mt5_analyst.run({"action": "analyze", "symbol": "gold", "timeframe": "H4"}, player=None)

    def account():
        from plugins import mt5_analyst
        return mt5_analyst.run({"action": "account"}, player=None)

    def email():
        from plugins import email_gmail
        return email_gmail.unread_line()

    return {"prayer": prayer, "weather": weather, "gold": gold, "account": account, "email": email}


def morning_brief(city: str = "", events=None, now: float | None = None, parts=None) -> dict:
    now = time.time() if now is None else now
    parts = parts or _real_parts()
    city = city or _city_from_memory()
    note = ""
    if not city:
        city, note = "Kuala Lumpur", " (no city saved - tell me yours)"
    try:
        events = calendar(now=now) if events is None else events
    except Exception:
        events = []
    sections = []

    def add(label, fn, *a):
        try:
            out = str(fn(*a) or "").strip()
        except Exception as e:
            out = f"unavailable ({e})"
        out = out.replace(" Details are in the panel.", "")
        if out or label != "Email":
            sections.append(f"{label}: {out}")

    add(f"Prayer times, {city}{note}", parts["prayer"], city)
    add(f"Weather, {city}", parts["weather"], city)
    add("Gold", parts["gold"])
    add("Account", parts["account"])
    if "email" in parts:
        add("Email", parts["email"])
    end = _local(now).replace(hour=23, minute=59, second=59).timestamp() + 6 * 3600
    today = gold_events(events, now, end)
    sections.append("High-impact USD news today: " + ("; ".join(_event_line(e) for e in today)
                                                      if today else "none"))
    text = f"Morning briefing - {_local(now):%A %d %B %Y}\n\n" + "\n\n".join(sections) \
        + f"\n\n{DISCLAIMER}"
    say = ("Morning briefing. Using only these facts, greet the user and give a short briefing "
           "in their language, under 40 seconds: the next prayer time, the weather, gold's trend, "
           "the account, unread email if listed, and any high-impact news today with its time. No trading advice.\n\n"
           + text[:3500])
    return {"title": "Morning briefing", "text": text, "say": say}
