"""plugins/traffic.py - PAK ABU: how long the drive takes right now, with traffic.

    "Jalan ke KLCC jam tak?"  "How long to the office?"  "Traffic home at 6pm?"

Uses TomTom (free tier, 2,500 requests a day): geocoding, then a route with
live traffic. The user pastes their own key in Setup -> PLUGIN SETTINGS ->
Traffic, with their home and work addresses; it is never written anywhere
else and never printed. Without a key it says how to get one, and can open
Google Maps' directions (which show live traffic) in the browser instead.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode

PLUGIN = {
    "name": "traffic",
    "description": (
        "Travel time by car right now (or at a time today) with live traffic: how long, how much "
        "slower than usual, distance and arrival time. Use for 'traffic to X', 'how long to drive "
        "to X', 'jalan jam tak'. origin defaults to the user's home; 'home'/'rumah' and "
        "'work'/'office'/'pejabat' are their saved places. action='open_map' opens Google Maps "
        "directions in the browser."),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "route (default) | open_map"},
            "destination": {"type": "STRING", "description": "Where to: a place, address, 'home' or 'work'"},
            "origin": {"type": "STRING", "description": "Where from (default: home)"},
            "depart_at": {"type": "STRING", "description": "Optional HH:MM today (or tomorrow if passed) to leave at"},
        },
        "required": [],
    },
}

PLUGIN_SETTINGS = {
    "namespace": "traffic",
    "title": "Traffic (TomTom)",
    "fields": [
        {"key": "api_key", "label": "TomTom API key (free at developer.tomtom.com)", "type": "password",
         "placeholder": "paste your key"},
        {"key": "home", "label": "Home address", "type": "text", "placeholder": "e.g. Seksyen 7, Shah Alam"},
        {"key": "work", "label": "Work address", "type": "text", "placeholder": "e.g. Menara KL, Kuala Lumpur"},
    ],
}

_HOME = {"home", "rumah", "my home", "my house", "house"}
_WORK = {"work", "office", "pejabat", "my office", "kerja", "tempat kerja"}
_NO_KEY = ("Traffic needs a free TomTom key: sign up at developer.tomtom.com, create a key, and "
           "paste it in Setup -> PLUGIN SETTINGS -> Traffic (TomTom), with your home and work "
           "addresses. Meanwhile I can open Google Maps directions, which show live traffic.")


# ── seams the tests replace ──────────────────────────────────────────────────
def _setting(key: str) -> str:
    from memory.config_manager import get_plugin_setting
    return str(get_plugin_setting("traffic", key, "") or "").strip()


def _http_get(url: str) -> bytes:
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "PakAbu"})
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.read()


def _open_url(url: str) -> None:
    import webbrowser
    webbrowser.open(url)


# ── helpers ──────────────────────────────────────────────────────────────────
def _place(text: str) -> tuple[str, str]:
    """(address to look up, how to say it). '' address = a saved place not set."""
    t = str(text or "").strip()
    low = t.lower()
    if not t or low in _HOME:
        return _setting("home"), "home"
    if low in _WORK:
        return _setting("work"), "work"
    return t, t


def _geocode(addr: str, key: str) -> tuple[float, float, str] | None:
    url = (f"https://api.tomtom.com/search/2/geocode/{quote(addr)}.json?"
           + urlencode({"key": key, "countrySet": "MY", "limit": 1, "language": "en-GB"}))
    res = json.loads(_http_get(url)).get("results") or []
    if not res:
        # Not in Malaysia? Try anywhere.
        url = (f"https://api.tomtom.com/search/2/geocode/{quote(addr)}.json?"
               + urlencode({"key": key, "limit": 1}))
        res = json.loads(_http_get(url)).get("results") or []
    if not res:
        return None
    p = res[0]["position"]
    return p["lat"], p["lon"], (res[0].get("address") or {}).get("freeformAddress", addr)


def _depart(text: str) -> str:
    if not text:
        return ""
    from core.routines.rules import parse_hhmm
    h, m = parse_hhmm(text)
    now = datetime.now()
    at = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if at <= now:
        at += timedelta(days=1)
    return at.strftime("%Y-%m-%dT%H:%M:%S")


def _mins(sec: float) -> str:
    m = max(1, round(sec / 60))
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def _clean(err: Exception, key: str) -> str:
    return str(err).replace(key, "***") if key else str(err)


# ── actions ──────────────────────────────────────────────────────────────────
def _open_map(p) -> str:
    dest, dest_say = _place(p.get("destination"))
    org, _ = _place(p.get("origin"))
    if not dest:
        return f"Where should the map go? Your {dest_say} address isn't saved yet."
    q = {"api": 1, "destination": dest, "travelmode": "driving"}
    if org:
        q["origin"] = org
    _open_url("https://www.google.com/maps/dir/?" + urlencode(q))
    return f"Opened Google Maps directions to {dest_say}; the colours on the route show the traffic."


def _route(p, player) -> str:
    if not str(p.get("destination") or "").strip():
        return "Where do you want to go?"
    key = _setting("api_key")
    if not key:
        return _NO_KEY
    dest, dest_say = _place(p.get("destination"))
    org, org_say = _place(p.get("origin"))
    for addr, say in ((org, org_say), (dest, dest_say)):
        if not addr:
            return (f"Where is your {say}? Save it in Setup -> PLUGIN SETTINGS -> Traffic, "
                    f"or tell me where you're starting from.")
    try:
        a = _geocode(org, key)
        b = _geocode(dest, key)
        if not a or not b:
            return f"I couldn't find {org_say if not a else dest_say} on the map."
        q = {"key": key, "traffic": "true", "travelMode": "car", "computeTravelTimeFor": "all"}
        dep = _depart(p.get("depart_at"))
        if dep:
            q["departAt"] = dep
        url = (f"https://api.tomtom.com/routing/1/calculateRoute/"
               f"{a[0]},{a[1]}:{b[0]},{b[1]}/json?" + urlencode(q))
        s = json.loads(_http_get(url))["routes"][0]["summary"]
    except ValueError as e:
        return f"I didn't understand the time: {e}"
    except Exception as e:
        return f"I couldn't get the traffic: {_clean(e, key)}"

    total, delay = s.get("travelTimeInSeconds", 0), s.get("trafficDelayInSeconds", 0)
    usual = s.get("noTrafficTravelTimeInSeconds", total - delay)
    km = s.get("lengthInMeters", 0) / 1000
    try:
        arrive = datetime.fromisoformat(s["arrivalTime"]).astimezone().strftime("%H:%M")
    except Exception:
        arrive = ""
    ratio = total / usual if usual else 1
    level = ("clear" if delay < 180 else "light" if ratio < 1.25 else
             "moderate" if ratio < 1.6 else "heavy")
    when = f"leaving at {p.get('depart_at')}" if dep else "now"
    detail = "\n".join([
        f"From: {a[2]}", f"To:   {b[2]}", "",
        f"Drive {when}: {_mins(total)}  ({km:.1f} km)",
        f"Without traffic: {_mins(usual)}",
        f"Traffic delay: {_mins(delay) if delay >= 60 else 'none'}  - {level}",
        f"Arrive about {arrive}" if arrive else "",
        "", "Live traffic from TomTom.",
    ])
    if player is not None:
        try:
            player.show_content(f"Traffic to {dest_say}", detail)
        except Exception as e:
            print(f"[traffic] panel: {e}")
    slower = f", {_mins(delay)} slower than usual ({level} traffic)" if delay >= 60 else ", traffic is clear"
    return (f"From {org_say} to {dest_say} {when}: {_mins(total)}{slower}, {km:.0f} km"
            + (f", arriving about {arrive}." if arrive else "."))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        if str(p.get("action") or "route").strip().lower() == "open_map":
            return _open_map(p)
        return _route(p, player)
    except Exception as e:
        return f"Traffic check failed: {e}"
