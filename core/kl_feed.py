"""core/kl_feed.py — the facts the KL city screen shows: the next prayer, unread
email, the gold price, the weather now, and Malaysia's headlines.

Each part is fetched on its own and fails on its own: a part that cannot be had
comes back as None (or an empty list) and the screen leaves it out, so nothing
on screen is ever made up. No Qt here; the window calls snapshot() from a worker
thread and hands the dict to the Qt thread by signal.

Headlines come from Google News' public RSS for Malaysia. The request carries
nothing about the user; the titles are shown as plain text and never acted on.
"""
from __future__ import annotations

import re
import time
import xml.etree.ElementTree as ET

NEWS_URL = "https://news.google.com/rss?hl=ms&gl=MY&ceid=MY:ms"
NEWS_TIMEOUT_S = 8
_NUM = re.compile(r"(\d[\d,]*\.\d+|\d[\d,]*)")


def next_prayer(fetch_day=None, zone_for=None, pick=None) -> tuple[str, str] | None:
    """('Asar', '16:36') for the user's saved zone (Kuala Lumpur when none)."""
    from plugins import malaysia
    zone, _place = (zone_for or malaysia._zone_for)("", "")
    if not zone:
        return None
    day = (fetch_day or malaysia._fetch_day)(zone)
    if not day:
        return None
    nxt = (pick or malaysia._next_prayer)(day)
    if nxt:
        return nxt
    return ("Subuh", day["fajr"]) if day.get("fajr") else None   # after Isyak: tomorrow's Subuh


def unread_count(line=None) -> int | None:
    """How many unread emails, or None when email isn't set up or the check failed."""
    from plugins import email_gmail
    text = (line if line is not None else email_gmail.unread_line()).strip()
    if not text or text.startswith("could not"):
        return None
    if text.startswith("no unread"):
        return 0
    m = re.match(r"(\d+)", text)
    return int(m.group(1)) if m else None


def gold_price(run=None) -> str | None:
    """Gold's bid from MT5 as shown there ('3,682.40'), or None when MT5 can't say."""
    if run is None:
        from plugins import mt5_analyst
        run = mt5_analyst.run
    text = str(run({"action": "price", "symbol": "gold"}, player=None) or "")
    m = re.search(r"bid\s+" + _NUM.pattern, text)
    if not m:
        return None
    raw = m.group(1).replace(",", "")
    try:
        return f"{float(raw):,.2f}"
    except ValueError:
        return None


def weather_now(city: str = "", today=None) -> dict | None:
    """{'temp': 29, 'rain': 60, 'place': 'Kuala Lumpur'} — rain is today's highest chance in %."""
    if today is None:
        from core.weather_met import weather_today as today
    if not city:
        from core.trading_day import _city_from_memory
        city = _city_from_memory() or "Kuala Lumpur"
    w = today(city)
    if not isinstance(w, dict) or w.get("now_c") is None:
        return None
    return {"temp": round(float(w["now_c"])), "rain": w.get("rain_chance_pct"), "place": w.get("place") or city}


def parse_headlines(raw: bytes, limit: int = 6) -> list[tuple[str, str]]:
    """[(headline, source)] from a Google News RSS document, newest first."""
    out = []
    root = ET.fromstring(raw)
    for item in root.iter("item"):
        title = " ".join(str(item.findtext("title") or "").split())
        source = " ".join(str(item.findtext("source") or "").split())
        if not title:
            continue
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].rstrip()
        if source and title.endswith(" | " + source):            # some papers repeat their name
            title = title[: -len(source) - 3].rstrip()
        elif not source and " - " in title:
            title, source = title.rsplit(" - ", 1)
        out.append((title, source))
        if len(out) >= limit:
            break
    return out


def malaysia_news(limit: int = 6, fetch=None) -> list[tuple[str, str]]:
    if fetch is None:
        import httpx

        def fetch(url):
            r = httpx.get(url, timeout=NEWS_TIMEOUT_S, follow_redirects=True,
                          headers={"User-Agent": "Mozilla/5.0 (PakAbu desktop assistant)"})
            r.raise_for_status()
            return r.content
    return parse_headlines(fetch(NEWS_URL), limit)


def split_headline(text: str, width: int = 34) -> tuple[str, str]:
    """A headline as two billboard lines; the second ends in … when it had to be cut."""
    words, a, b = text.split(), "", ""
    for w in words:
        if not b and len(a) + len(w) + 1 <= width:
            a = (a + " " + w).strip()
        else:
            b = (b + " " + w).strip()
    if len(b) > width:
        b = b[: width - 1].rstrip() + "…"
    return a, b


def snapshot(parts: dict | None = None) -> dict:
    """Everything at once, each part guarded. Keys: prayer, email, gold, weather,
    news, at (time.time())."""
    parts = parts or {"prayer": next_prayer, "email": unread_count, "gold": gold_price,
                      "weather": weather_now, "news": malaysia_news}
    out = {"at": time.time()}
    for key, fn in parts.items():
        try:
            out[key] = fn()
        except Exception as e:
            print(f"[KL feed] {key} unavailable: {str(e)[:120]}")
            out[key] = [] if key == "news" else None
    return out
