"""
MT5 analyst — read-only market and account analysis from the MetaTrader 5
terminal running on this computer.

Uses MetaQuotes' official `MetaTrader5` package, which talks to the running
terminal and its existing login. No password is ever needed or stored.

READ-ONLY BY DESIGN
    This file never calls order_send, order_check, position close/modify or any
    other trading function, and must not be extended to. A voice assistant hears
    through speech recognition; a misheard "buy" on a real account is not a
    risk worth any convenience. Everything here reads.

NUMBERS, NOT GUESSES
    Every figure (trend, RSI, ATR, levels, win rate) is computed here from the
    terminal's own data. No model is asked to read a chart, so nothing it says
    can be invented. Descriptions say what the data shows; they are not advice.

Actions
    analyze   one symbol on one timeframe
    multi     one symbol on D1 / H4 / H1 side by side
    movers    Market Watch symbols ranked by today's move
    price     bid / ask / spread
    account   balance, equity, margin, open positions
    history   closed-trade statistics over the last N days
"""

import threading
import time
from datetime import datetime, timedelta, timezone

PLUGIN = {
    "name": "mt5_analyst",
    "description": (
        "Read-only forex/market analysis from the user's MetaTrader 5 (MT5) "
        "terminal. Use for: analysing a symbol or pair (trend, RSI, ATR, support "
        "and resistance) on a timeframe; comparing timeframes; today's biggest "
        "movers; a current price or spread; the trading account (balance, equity, "
        "open positions); and reviewing past trades (win rate, profit by symbol). "
        "It CANNOT place, close or modify trades — if asked to trade, say so. "
        "Do NOT use web_search for these; this reads the user's own MT5."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["analyze", "multi", "movers", "price", "account", "history",
                         "save_strategy", "show_strategy"],
                "description": (
                    "analyze = one symbol on one timeframe; multi = one symbol on "
                    "daily, 4-hour and 1-hour; movers = biggest moves today; "
                    "price = current quote; account = balance and open positions; "
                    "history = closed-trade statistics; save_strategy = keep the "
                    "user's own trading rules for a symbol (text, in full, in their "
                    "words); show_strategy = read them back."
                ),
            },
            "symbol": {"type": "STRING",
                       "description": "Symbol as the user said it: 'EURUSD', "
                                      "'euro dollar', 'gold', 'cable'."},
            "timeframe": {"type": "STRING",
                          "description": "For analyze: M1, M5, M15, M30, H1, H4, "
                                         "D1, W1 or MN1 (default H4). Spoken forms "
                                         "like '4 hour' or 'daily' are fine."},
            "text": {"type": "STRING",
                     "description": "For save_strategy: the user's complete rules for "
                                    "this symbol, in full. Replaces the saved ones."},
            "days": {"type": "INTEGER",
                     "description": "For history: how many days back (default 30)."},
        },
        "required": ["action"],
    },
}

DISCLAIMER = "Analysis of your MT5 data, not trading advice."
_LOCK = threading.Lock()          # the MetaTrader5 module is one global connection

_ALIASES = {
    "gold": "XAUUSD", "silver": "XAGUSD", "cable": "GBPUSD", "fiber": "EURUSD",
    "fibre": "EURUSD", "euro": "EURUSD", "euro dollar": "EURUSD",
    "pound": "GBPUSD", "pound dollar": "GBPUSD", "sterling": "GBPUSD",
    "aussie": "AUDUSD", "kiwi": "NZDUSD", "loonie": "USDCAD", "swissy": "USDCHF",
    "yen": "USDJPY", "dollar yen": "USDJPY", "gopher": "GBPJPY", "guppy": "GBPJPY",
    "bitcoin": "BTCUSD", "ethereum": "ETHUSD", "ether": "ETHUSD",
    "dogecoin": "DOGEUSD", "doge": "DOGEUSD", "ripple": "XRPUSD", "solana": "SOLUSD",
    "cardano": "ADAUSD", "litecoin": "LTCUSD", "oil": "WTI", "crude": "WTI",
    "nasdaq": "NAS100", "dow": "US30", "s&p": "SPX500", "dax": "GER40",
}

_TF_WORDS = {
    "M1": ("m1", "1m", "1 minute", "one minute"),
    "M5": ("m5", "5m", "5 minute", "five minute"),
    "M15": ("m15", "15m", "15 minute", "fifteen minute", "quarter hour"),
    "M30": ("m30", "30m", "30 minute", "thirty minute", "half hour"),
    "H1": ("h1", "1h", "1 hour", "one hour", "hourly", "60 minute"),
    "H4": ("h4", "4h", "4 hour", "four hour"),
    "D1": ("d1", "1d", "daily", "day", "1 day"),
    "W1": ("w1", "1w", "weekly", "week"),
    "MN1": ("mn1", "mn", "monthly", "month"),
}


# ─────────────────────────────────────────────────────────────────────────────
#  Connection
# ─────────────────────────────────────────────────────────────────────────────
class _MT5:
    """`with _MT5() as mt5:` — attach to the running terminal, detach after."""

    def __enter__(self):
        _LOCK.acquire()
        try:
            import MetaTrader5 as mt5
        except ImportError:
            _LOCK.release()
            raise RuntimeError("the MetaTrader5 package isn't installed — run "
                               "'pip install MetaTrader5' in Mark-LVIII's environment")
        if not mt5.initialize():
            err = mt5.last_error()
            _LOCK.release()
            raise RuntimeError(f"I couldn't connect to MetaTrader 5 ({err[1]}). "
                               f"Is the terminal open and logged in?")
        self.mt5 = mt5
        return mt5

    def __exit__(self, *exc):
        try:
            self.mt5.shutdown()
        finally:
            _LOCK.release()
        return False


def _timeframe(mt5, text: str):
    t = (text or "H4").strip().lower().replace("-", " ").replace("hours", "hour") \
        .replace("minutes", "minute").replace("mins", "minute").replace("min", "minute")
    for code, words in _TF_WORDS.items():
        if t == code.lower() or t in words:
            return code, getattr(mt5, f"TIMEFRAME_{code}")
    # Longest phrase first: "15 minute" contains "5 minute".
    pairs = sorted(((w, code) for code, words in _TF_WORDS.items()
                    for w in words if len(w) > 2), key=lambda wc: -len(wc[0]))
    for w, code in pairs:
        if w in t:
            return code, getattr(mt5, f"TIMEFRAME_{code}")
    return "H4", mt5.TIMEFRAME_H4


def _symbol(mt5, text: str) -> str:
    """Broker symbol from what the user said, tolerant of suffixes like '.pro'."""
    raw = (text or "").strip()
    if not raw:
        return ""
    names = [s.name for s in (mt5.symbols_get() or [])]
    key = raw.lower()
    target = _ALIASES.get(key, raw).upper().replace("/", "").replace(" ", "")
    upper = {n.upper(): n for n in names}
    if target in upper:
        return upper[target]
    starts = [n for n in names if n.upper().startswith(target)]
    if starts:
        return min(starts, key=len)
    contains = [n for n in names if target in n.upper()]
    if contains:
        return min(contains, key=len)
    if target == "WTI":
        for alt in ("USOIL", "XTIUSD", "WTI", "CL"):
            hit = [n for n in names if alt in n.upper()]
            if hit:
                return min(hit, key=len)
    return ""


def _rates(mt5, symbol: str, tf, count: int):
    r = mt5.copy_rates_from_pos(symbol, tf, 0, count)
    if r is None or len(r) == 0:
        mt5.symbol_select(symbol, True)       # data needs the symbol in Market Watch
        time.sleep(0.3)
        r = mt5.copy_rates_from_pos(symbol, tf, 0, count)
    return r


# ─────────────────────────────────────────────────────────────────────────────
#  Indicators (numpy, Wilder smoothing where the textbook uses it)
# ─────────────────────────────────────────────────────────────────────────────
def _ema(x, n):
    import numpy as np
    out = np.empty_like(x, dtype=float)
    a = 2.0 / (n + 1)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def _wilder(x, n):
    import numpy as np
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    out[n - 1] = x[:n].mean()
    for i in range(n, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def _rsi(close, n=14):
    import numpy as np
    d = np.diff(close)
    gain = _wilder(np.where(d > 0, d, 0.0), n)
    loss = _wilder(np.where(d < 0, -d, 0.0), n)
    rs = gain[-1] / loss[-1] if loss[-1] else float("inf")
    return 100.0 if rs == float("inf") else 100 - 100 / (1 + rs)


def _atr(high, low, close, n=14):
    import numpy as np
    prev = np.concatenate([[close[0]], close[:-1]])
    tr = np.maximum(high - low, np.maximum(abs(high - prev), abs(low - prev)))
    return float(_wilder(tr, n)[-1])


def _swings(high, low, wing=2):
    """Fractal swing highs and lows: a bar higher/lower than `wing` bars each side."""
    hs, ls = [], []
    for i in range(wing, len(high) - wing):
        if high[i] == max(high[i - wing:i + wing + 1]):
            hs.append(float(high[i]))
        if low[i] == min(low[i - wing:i + wing + 1]):
            ls.append(float(low[i]))
    return hs, ls


def _levels(price, highs, lows, atr, k=3):
    """Nearest distinct levels above and below price, merged within 0.3 ATR."""
    def merge(vals):
        out = []
        for v in sorted(vals):
            if out and abs(v - out[-1][0]) <= 0.3 * atr:
                out[-1] = ((out[-1][0] * out[-1][1] + v) / (out[-1][1] + 1), out[-1][1] + 1)
            else:
                out.append((v, 1))
        return out
    pool = merge(highs + lows)
    gap = 0.15 * atr          # a level at the current price is not a level
    above = sorted([lv for lv in pool if lv[0] > price + gap], key=lambda lv: lv[0])[:k]
    below = sorted([lv for lv in pool if lv[0] < price - gap], key=lambda lv: -lv[0])[:k]
    return above, below


def _study(mt5, symbol: str, tf_code: str, tf) -> dict:
    import numpy as np
    r = _rates(mt5, symbol, tf, 400)
    if r is None or len(r) < 60:
        raise RuntimeError(f"not enough {tf_code} history for {symbol}")
    o, h, l, c = (r["open"].astype(float), r["high"].astype(float),
                  r["low"].astype(float), r["close"].astype(float))
    info = mt5.symbol_info(symbol)
    digits = info.digits if info else 5
    price = c[-1]
    e20, e50 = _ema(c, 20)[-1], _ema(c, 50)[-1]
    e200 = _ema(c, 200)[-1] if len(c) >= 200 else None
    e50_prev = _ema(c, 50)[-11]
    atr = _atr(h, l, c)
    rsi = _rsi(c)
    hs, ls = _swings(h[-150:], l[-150:])
    above, below = _levels(price, hs, ls, atr)

    score = 0
    score += 1 if price > e50 else -1
    score += 1 if e20 > e50 else -1
    if e200 is not None:
        score += 1 if e50 > e200 else -1
    score += 1 if e50 > e50_prev else -1
    trend = ("uptrend" if score >= 3 else "downtrend" if score <= -3
             else "leaning up" if score > 0 else "leaning down" if score < 0 else "sideways")

    rhs, rls = hs[-3:], ls[-3:]
    structure = ""
    if len(rhs) >= 2 and len(rls) >= 2:
        if rhs[-1] > rhs[-2] and rls[-1] > rls[-2]:
            structure = "higher highs and higher lows"
        elif rhs[-1] < rhs[-2] and rls[-1] < rls[-2]:
            structure = "lower highs and lower lows"
        else:
            structure = "mixed swings"

    rsi_note = ("overbought" if rsi >= 70 else "oversold" if rsi <= 30
                else "bullish momentum" if rsi >= 55 else "bearish momentum" if rsi <= 45
                else "neutral momentum")
    chg = (price - c[-21]) / c[-21] * 100 if len(c) > 21 else 0.0
    return {
        "symbol": symbol, "tf": tf_code, "digits": digits, "price": price,
        "ema20": e20, "ema50": e50, "ema200": e200, "atr": atr,
        "atr_pct": atr / price * 100, "rsi": rsi, "rsi_note": rsi_note,
        "trend": trend, "score": score, "structure": structure,
        "above": above, "below": below, "chg20": chg,
        "bar_time": datetime.fromtimestamp(int(r["time"][-1]), tz=timezone.utc),
    }


def _fmt(v, d):
    return f"{v:.{d}f}" if v is not None else "—"


def _study_text(s: dict) -> str:
    d = s["digits"]
    lines = [
        f"{s['symbol']} · {s['tf']} · last bar {s['bar_time']:%Y-%m-%d %H:%M} (server)",
        f"Price {_fmt(s['price'], d)}   change over 20 bars {s['chg20']:+.2f}%",
        f"Trend: {s['trend']} (score {s['score']:+d} of ±4)"
        + (f" · recent swings: {s['structure']}" if s["structure"] else ""),
        f"EMA20 {_fmt(s['ema20'], d)}   EMA50 {_fmt(s['ema50'], d)}   "
        f"EMA200 {_fmt(s['ema200'], d)}",
        f"RSI(14) {s['rsi']:.1f} — {s['rsi_note']}",
        f"ATR(14) {_fmt(s['atr'], d)} ({s['atr_pct']:.2f}% of price)",
        "Resistance: " + (", ".join(f"{_fmt(v, d)}" + (f" ×{n}" if n > 1 else "")
                                    for v, n in s["above"]) or "none nearby"),
        "Support: " + (", ".join(f"{_fmt(v, d)}" + (f" ×{n}" if n > 1 else "")
                                 for v, n in s["below"]) or "none nearby"),
        "",
        "×n = levels where several swing points cluster. " + DISCLAIMER,
    ]
    return "\n".join(lines)


def _study_speech(s: dict) -> str:
    d = s["digits"]
    sup = _fmt(s["below"][0][0], d) if s["below"] else None
    res = _fmt(s["above"][0][0], d) if s["above"] else None
    lv = ""
    if sup and res:
        lv = f" Nearest support {sup}, resistance {res}."
    elif sup:
        lv = f" Nearest support {sup}."
    elif res:
        lv = f" Nearest resistance {res}."
    return (f"{s['symbol']} on the {s['tf']} is at {_fmt(s['price'], d)}, "
            f"{s['trend']}, RSI {s['rsi']:.0f} ({s['rsi_note']}), "
            f"ATR {_fmt(s['atr'], d)}.{lv} Details are in the panel.")


def _macd(close, fast=12, slow=26, sig=9):
    line = _ema(close, fast) - _ema(close, slow)
    signal = _ema(line, sig)
    return line, signal, line - signal


def snapshot(symbol_text: str, timeframes=("H4", "H1", "M15")) -> str:
    """Live numbers for ChatGPT or Claude to analyse: quote, then per timeframe
    the last closed bar, EMAs, RSI, MACD, ATR and levels, then open positions on
    the symbol. Read-only. Raises RuntimeError / ValueError when MT5 cannot
    give them, so nobody analyses a market without its data."""
    with _MT5() as mt5:
        sym = _need_symbol(mt5, {"symbol": symbol_text})
        tick = mt5.symbol_info_tick(sym)
        info = mt5.symbol_info(sym)
        d = info.digits if info else 5
        out = [f"LIVE MT5 DATA — read just now from the user's MetaTrader 5 terminal (read-only).",
               f"Symbol {sym}"]
        if tick:
            when = datetime.fromtimestamp(int(tick.time), tz=timezone.utc)
            spread = round((tick.ask - tick.bid) / info.point) if info and info.point else 0
            out.append(f"Quote: bid {_fmt(tick.bid, d)}  ask {_fmt(tick.ask, d)}  spread {spread} points  "
                       f"(server time {when:%Y-%m-%d %H:%M})")
        else:
            out.append("Quote: none right now (market may be closed)")
        for code in timeframes:
            tf = getattr(mt5, f"TIMEFRAME_{code}")
            s = _study(mt5, sym, code, tf)
            r = _rates(mt5, sym, tf, 400)
            c = r["close"].astype(float)
            line, sig, hist = _macd(c)
            cross = ("bullish (line above signal)" if line[-1] > sig[-1] else "bearish (line below signal)")
            if (line[-2] - sig[-2]) * (line[-1] - sig[-1]) < 0:
                cross += ", crossed on the latest bar"
            closed = datetime.fromtimestamp(int(r["time"][-2]), tz=timezone.utc)
            out += [
                "",
                f"[{code}] last closed bar {closed:%Y-%m-%d %H:%M}: close {_fmt(c[-2], d)} · forming bar {_fmt(c[-1], d)}",
                f"  EMA20 {_fmt(s['ema20'], d)}  EMA50 {_fmt(s['ema50'], d)}  EMA200 {_fmt(s['ema200'], d)}",
                f"  RSI(14) {s['rsi']:.1f}  ·  ATR(14) {_fmt(s['atr'], d)}  ·  trend {s['trend']} (score {s['score']:+d}/4)",
                f"  MACD(12,26,9) line {line[-1]:.{d}f}  signal {sig[-1]:.{d}f}  hist {hist[-1]:.{d}f} — {cross}",
                "  Resistance: " + (", ".join(_fmt(v, d) for v, _n in s["above"]) or "none nearby"),
                "  Support: " + (", ".join(_fmt(v, d) for v, _n in s["below"]) or "none nearby"),
            ]
        pos = mt5.positions_get(symbol=sym) or ()
        out.append("")
        out.append(f"Open positions on {sym}: {len(pos)}")
        for x in pos[:10]:
            side = "buy" if getattr(x, "type", 0) == 0 else "sell"
            out.append(f"  {side} {x.volume} @ {_fmt(x.price_open, d)}  SL {_fmt(x.sl or None, d)}  "
                       f"TP {_fmt(x.tp or None, d)}  P/L {x.profit:+.2f}")
    return "\n".join(out)


# ─────────────────────────────────────────────────────────────────────────────
#  Actions
# ─────────────────────────────────────────────────────────────────────────────
def _need_symbol(mt5, p) -> str:
    sym = _symbol(mt5, p.get("symbol", ""))
    if not sym:
        raise ValueError(f"I couldn't find '{p.get('symbol', '')}' in your MT5 "
                         f"symbols." if p.get("symbol") else "Which symbol?")
    return sym


def _analyze(p, player) -> str:
    with _MT5() as mt5:
        sym = _need_symbol(mt5, p)
        code, tf = _timeframe(mt5, p.get("timeframe", "H4"))
        s = _study(mt5, sym, code, tf)
    _show(player, f"{sym} {code}", _study_text(s))
    return _study_speech(s)


def _multi(p, player) -> str:
    with _MT5() as mt5:
        sym = _need_symbol(mt5, p)
        studies = [_study(mt5, sym, code, getattr(mt5, f"TIMEFRAME_{code}"))
                   for code in ("D1", "H4", "H1")]
    d = studies[0]["digits"]
    rows = [f"{s['tf']:>3}  {s['trend']:<12}  RSI {s['rsi']:5.1f}  "
            f"ATR {_fmt(s['atr'], d)}  vs EMA50 "
            f"{'above' if s['price'] > s['ema50'] else 'below'}" for s in studies]
    ups = sum(1 for s in studies if s["score"] > 0)
    downs = sum(1 for s in studies if s["score"] < 0)
    verdict = ("all three timeframes lean up" if ups == 3 else
               "all three timeframes lean down" if downs == 3 else
               "the timeframes disagree")
    text = (f"{sym} · price {_fmt(studies[0]['price'], d)}\n\n" + "\n".join(rows)
            + f"\n\nAlignment: {verdict}.\n\n" + DISCLAIMER)
    _show(player, f"{sym} D1/H4/H1", text)
    parts = ", ".join(f"{s['tf']} {s['trend']}" for s in studies)
    return f"{sym}: {parts}. Overall, {verdict}."


def _movers(p, player) -> str:
    rows = []
    with _MT5() as mt5:
        for s in mt5.symbols_get() or []:
            if not s.visible:
                continue
            r = mt5.copy_rates_from_pos(s.name, mt5.TIMEFRAME_D1, 0, 16)
            if r is None or len(r) < 16:
                continue
            c, h, l = r["close"].astype(float), r["high"].astype(float), r["low"].astype(float)
            chg = (c[-1] - c[-2]) / c[-2] * 100
            atr = _atr(h[:-1], l[:-1], c[:-1])
            rng = (h[-1] - l[-1]) / atr if atr else 0.0
            rows.append((s.name, chg, rng))
    if not rows:
        return "I couldn't read today's prices from MT5."
    rows.sort(key=lambda x: -abs(x[1]))
    text = "Today vs yesterday's close   (range = today's high-low ÷ 14-day ATR)\n\n" + \
        "\n".join(f"{n:<10} {c:+6.2f}%   range {g:4.2f}×" for n, c, g in rows[:15]) + \
        "\n\n" + DISCLAIMER
    _show(player, "Today's movers", text)
    top = ", ".join(f"{n} {c:+.2f}%" for n, c, _ in rows[:3])
    return f"Biggest moves today: {top}. The full list is in the panel."


def _price(p, player) -> str:
    with _MT5() as mt5:
        sym = _need_symbol(mt5, p)
        t = mt5.symbol_info_tick(sym)
        info = mt5.symbol_info(sym)
    if not t or not info:
        return f"No live quote for {sym} right now — the market may be closed."
    d = info.digits
    spread_pts = round((t.ask - t.bid) / info.point) if info.point else 0
    return (f"{sym}: bid {_fmt(t.bid, d)}, ask {_fmt(t.ask, d)}, "
            f"spread {spread_pts} points.")


def _account(p, player) -> str:
    with _MT5() as mt5:
        a = mt5.account_info()
        pos = mt5.positions_get() or []
    if a is None:
        return "MT5 didn't return account details."
    kind = {0: "demo", 1: "contest", 2: "real"}.get(a.trade_mode, "")
    lines = [f"{a.server} · {kind} account · {a.currency} · 1:{a.leverage}",
             f"Balance {a.balance:,.2f}   Equity {a.equity:,.2f}   "
             f"Floating {a.profit:+,.2f}",
             f"Margin {a.margin:,.2f}   Free {a.margin_free:,.2f}   "
             f"Level {a.margin_level:,.0f}%" if a.margin else
             f"Margin 0   Free {a.margin_free:,.2f}", ""]
    if pos:
        lines.append("Open positions:")
        for x in pos:
            side = "BUY " if x.type == 0 else "SELL"
            lines.append(f"  {side} {x.symbol:<8} {x.volume:>5.2f} lots @ {x.price_open}"
                         f"  now {x.price_current}  P/L {x.profit + x.swap:+,.2f}"
                         + (f"  SL {x.sl}" if x.sl else "  no SL")
                         + (f"  TP {x.tp}" if x.tp else ""))
    else:
        lines.append("No open positions.")
    _show(player, "MT5 account", "\n".join(lines))
    return (f"Balance {a.balance:,.2f} {a.currency}, equity {a.equity:,.2f}, "
            f"{len(pos)} open position{'s' if len(pos) != 1 else ''} with "
            f"{a.profit:+,.2f} floating. Details are in the panel.")


def _history(p, player) -> str:
    days = p.get("days") or 30
    try:
        days = max(1, min(int(days), 3650))
    except (TypeError, ValueError):
        days = 30
    end = datetime.now() + timedelta(days=1)
    start = end - timedelta(days=days + 1)
    with _MT5() as mt5:
        deals = mt5.history_deals_get(start, end) or []
        out_entries = {mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_INOUT, mt5.DEAL_ENTRY_OUT_BY}
        trade_types = {mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL}
        closed = [d for d in deals if d.entry in out_entries and d.type in trade_types]
    if not closed:
        return f"No closed trades in the last {days} days."
    nets = [d.profit + d.swap + d.commission + getattr(d, "fee", 0.0) for d in closed]
    wins = [n for n in nets if n > 0]
    losses = [n for n in nets if n < 0]
    total = sum(nets)
    pf = (sum(wins) / -sum(losses)) if losses else float("inf")
    by_sym: dict = {}
    by_day: dict = {}
    for d, n in zip(closed, nets):
        by_sym.setdefault(d.symbol, []).append(n)
        day = datetime.fromtimestamp(d.time, tz=timezone.utc).strftime("%a")
        by_day.setdefault(day, []).append(n)
    sym_rows = sorted(by_sym.items(), key=lambda kv: sum(kv[1]))
    day_order = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    lines = [
        f"Last {days} days · {len(closed)} closed trades",
        f"Net {total:+,.2f}   Win rate {len(wins) / len(nets) * 100:.0f}% "
        f"({len(wins)}W / {len(losses)}L)",
        f"Average win {(sum(wins) / len(wins)) if wins else 0:+,.2f}   "
        f"Average loss {(sum(losses) / len(losses)) if losses else 0:+,.2f}   "
        f"Profit factor {'∞' if pf == float('inf') else f'{pf:.2f}'}",
        f"Best {max(nets):+,.2f}   Worst {min(nets):+,.2f}",
        "", "By symbol:",
        *[f"  {s:<10} {sum(v):+10,.2f}   {len(v)} trades, "
          f"{sum(1 for x in v if x > 0) / len(v) * 100:.0f}% wins" for s, v in sym_rows],
        "", "By weekday (server time):",
        *[f"  {d}  {sum(by_day[d]):+10,.2f}   {len(by_day[d])} trades"
          for d in day_order if d in by_day],
        "", DISCLAIMER,
    ]
    _show(player, f"Trades · {days} days", "\n".join(lines))
    worst = sym_rows[0]
    best = sym_rows[-1]
    return (f"{len(closed)} trades in {days} days, net {total:+,.2f}, "
            f"win rate {len(wins) / len(nets) * 100:.0f} percent. Best symbol "
            f"{best[0]} at {sum(best[1]):+,.2f}, worst {worst[0]} at "
            f"{sum(worst[1]):+,.2f}. Details are in the panel.")


# ─────────────────────────────────────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────────────────────────────────────
def _show(player, title: str, text: str) -> None:
    if player:
        try:
            player.show_content(title, text)
        except Exception:
            pass


def _save_strategy(p, player) -> str:
    from plugins import _strategies as S
    k = S.save(p.get("symbol") or "", p.get("text") or "")
    _show(player, f"{k} strategy saved", S.load(k) or "")
    return f"Saved your {k} strategy. I'll send it with every {k} question to ChatGPT or Claude."


def _show_strategy(p, player) -> str:
    from plugins import _strategies as S
    k = S.key(p.get("symbol") or "")
    text = S.load(k) if k else None
    if not text:
        return f"There's no saved strategy for {k or 'that symbol'} yet."
    _show(player, f"{k} strategy", text)
    return f"Your {k} strategy: {text}"


_ACTIONS = {"analyze": _analyze, "multi": _multi, "movers": _movers,
            "price": _price, "account": _account, "history": _history,
            "save_strategy": _save_strategy, "show_strategy": _show_strategy}


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters or {}
    action = (p.get("action") or "analyze").strip().lower()
    fn = _ACTIONS.get(action)
    if fn is None:
        return (f"I can't do '{action}' with MT5. I can analyse a symbol, compare "
                f"timeframes, list movers, quote a price, show the account or "
                f"review trades — but I never place or change trades.")
    try:
        return fn(p, player)
    except (RuntimeError, ValueError) as e:
        return str(e)
    except Exception as e:
        return f"The MT5 analysis failed: {e}"
