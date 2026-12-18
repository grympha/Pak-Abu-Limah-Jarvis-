"""plugins/malaysia.py — Pak Abu's local knowledge: Malaysian public holidays
and today's prayer times.

Holidays come from the `holidays` package (offline, national plus the state's
own). Prayer times come from JAKIM's e-Solat service, the official source, by
zone; the user's area is saved through config_manager. Read-only: nothing here
changes anything on the computer.

Everything JAKIM sends back is checked before it is used: only times shaped
HH:MM(:SS) and a Hijri date shaped YYYY-MM-DD are ever repeated.
"""
from __future__ import annotations

import datetime as dt
import re

import httpx

PLUGIN = {
    "name": "malaysia",
    "description": (
        "Malaysian local information. action='prayer' gives today's prayer times "
        "(waktu solat) from JAKIM for a town or JAKIM zone code, or the saved area; "
        "action='holidays' lists upcoming public holidays (cuti umum) for a state; "
        "action='today' gives today's date, Hijri date, any holiday and the next "
        "prayer; action='set_area' saves the user's town or zone for next time."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["prayer", "holidays", "today", "set_area"]},
            "town": {"type": "STRING", "description": "Town or city, e.g. Kuala Lumpur, Ipoh, Johor Bahru"},
            "zone": {"type": "STRING", "description": "JAKIM zone code such as WLY01 or SGR01"},
            "state": {"type": "STRING", "description": "State for holidays, e.g. Selangor, Pulau Pinang, KL"},
            "days": {"type": "INTEGER", "description": "How many days ahead to list holidays (default 60)"},
        },
        "required": ["action"],
    },
}

JAKIM_URL = "https://www.e-solat.gov.my/index.php"
TIMEOUT_S = 8.0

try:
    from zoneinfo import ZoneInfo
    MYT = ZoneInfo("Asia/Kuala_Lumpur")
except Exception:                                   # no tz database: fixed UTC+8
    MYT = dt.timezone(dt.timedelta(hours=8), "MYT")

# Town → JAKIM zone. Only zones checked against JAKIM's published list; any
# other place can still be given by its zone code.
_TOWNS = {
    "kuala lumpur": "WLY01", "kl": "WLY01", "putrajaya": "WLY01",
    "shah alam": "SGR01", "petaling jaya": "SGR01", "pj": "SGR01", "subang jaya": "SGR01",
    "hulu langat": "SGR01", "kajang": "SGR01", "selangor": "SGR01",
    "pulau pinang": "PNG01", "penang": "PNG01", "george town": "PNG01", "georgetown": "PNG01",
    "melaka": "MLK01", "malacca": "MLK01",
    "johor bahru": "JHR02", "jb": "JHR02", "kota tinggi": "JHR02", "mersing": "JHR02",
    "ipoh": "PRK02", "kuala kangsar": "PRK02", "batu gajah": "PRK02", "kampar": "PRK02",
    "kuantan": "PHG02", "pekan": "PHG02",
    "kota bharu": "KTN01", "kelantan": "KTN01",
    "kangar": "PLS01", "perlis": "PLS01", "arau": "PLS01",
}
_TOWN_NAMES = {"WLY01": "Kuala Lumpur", "SGR01": "Selangor", "PNG01": "Pulau Pinang",
               "MLK01": "Melaka", "JHR02": "Johor Bahru", "PRK02": "Ipoh",
               "PHG02": "Kuantan", "KTN01": "Kota Bharu", "PLS01": "Perlis"}
_ZONE_RE = re.compile(r"^[A-Z]{3}\d{2}$")

# Zone prefix → state code in the `holidays` package.
_ZONE_STATE = {"JHR": "01", "KDH": "02", "KTN": "03", "MLK": "04", "NGS": "05", "PHG": "06",
               "PNG": "07", "PRK": "08", "PLS": "09", "SGR": "10", "TRG": "11", "SBH": "12",
               "SWK": "13", "WLY": "14"}
_STATE_EXTRA = {"kl": "14", "kuala lumpur": "14", "wp kuala lumpur": "14", "penang": "07",
                "malacca": "04", "putrajaya": "16", "labuan": "15", "n9": "05",
                "negri sembilan": "05", "johore": "01"}
_STATE_NAMES = {"01": "Johor", "02": "Kedah", "03": "Kelantan", "04": "Melaka",
                "05": "Negeri Sembilan", "06": "Pahang", "07": "Pulau Pinang", "08": "Perak",
                "09": "Perlis", "10": "Selangor", "11": "Terengganu", "12": "Sabah",
                "13": "Sarawak", "14": "Kuala Lumpur", "15": "Labuan", "16": "Putrajaya"}

# JAKIM field → the name Malaysians use, in the order of the day
_PRAYERS = (("fajr", "Subuh"), ("syuruk", "Syuruk"), ("dhuhr", "Zohor"),
            ("asr", "Asar"), ("maghrib", "Maghrib"), ("isha", "Isyak"))
_TIME_RE = re.compile(r"^(\d{2}):(\d{2})(?::\d{2})?$")
_HIJRI_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_cache: dict = {}


# ── seams the tests replace ──────────────────────────────────────────────────
def _now() -> dt.datetime:
    return dt.datetime.now(MYT)


def _load_cfg() -> dict:
    try:
        from memory.config_manager import get_plugin_config
        return get_plugin_config("malaysia")
    except Exception:
        return {}


def _save_cfg(values: dict) -> None:
    from memory.config_manager import save_plugin_config
    save_plugin_config("malaysia", values)


# ── helpers ──────────────────────────────────────────────────────────────────
def _text(v) -> str:
    return " ".join(v.split()) if isinstance(v, str) else ""


def _zone_for(town: str, zone: str) -> tuple[str | None, str]:
    """(zone code or None, what to call it)."""
    z = _text(zone).upper()
    if z:
        return (z if _ZONE_RE.match(z) else None), _TOWN_NAMES.get(z, z)
    t = _text(town)
    if t:
        z = _TOWNS.get(t.lower())
        if not z and _ZONE_RE.match(t.upper()):
            z = t.upper()
        return z, (t.title() if z else t)
    saved = _text(_load_cfg().get("zone")).upper()
    if _ZONE_RE.match(saved):
        return saved, _text(_load_cfg().get("town")) or _TOWN_NAMES.get(saved, saved)
    return "WLY01", "Kuala Lumpur"


def _state_code(name) -> str | None:
    n = _text(name)
    if not n:
        return None
    if n in _STATE_NAMES:
        return n
    low = n.lower()
    if low in _STATE_EXTRA:
        return _STATE_EXTRA[low]
    try:
        import holidays
        for alias, code in holidays.Malaysia.subdivisions_aliases.items():
            if alias.lower() == low:
                return code
    except Exception:
        pass
    for code, full in _STATE_NAMES.items():
        if full.lower() == low:
            return code
    z = _TOWNS.get(low)
    return _ZONE_STATE.get(z[:3]) if z else None


def _fetch_day(zone: str) -> dict | None:
    """Today's row from JAKIM for a zone, checked; None when unusable."""
    key = (zone, _now().date())
    if key in _cache:
        return _cache[key]
    r = httpx.get(JAKIM_URL, params={"r": "esolatApi/takwimsolat", "period": "today", "zone": zone},
                  timeout=TIMEOUT_S, follow_redirects=True)
    r.raise_for_status()
    data = r.json()
    rows = data.get("prayerTime") if isinstance(data, dict) else None
    if not rows or not isinstance(rows, list) or not isinstance(rows[0], dict):
        return None
    row = rows[0]
    out = {}
    for field, _name in _PRAYERS:
        m = _TIME_RE.match(_text(row.get(field)))
        if m:
            out[field] = f"{m.group(1)}:{m.group(2)}"
    if not out:
        return None
    hijri = _text(row.get("hijri"))
    out["hijri"] = hijri if _HIJRI_RE.match(hijri) else ""
    _cache[key] = out
    return out


def _next_prayer(day: dict) -> tuple[str, str] | None:
    now = _now().strftime("%H:%M")
    for field, name in _PRAYERS:
        if field == "syuruk":
            continue
        t = day.get(field)
        if t and t > now:
            return name, t
    return None


def _prayer_line(day: dict) -> str:
    return ", ".join(f"{name} {day[f]}" for f, name in _PRAYERS if day.get(f))


def _holidays_between(state: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, str]]:
    import holidays
    years = list(range(start.year, end.year + 1))
    cal = holidays.Malaysia(subdiv=state, years=years)
    return sorted((d, n) for d, n in cal.items() if start <= d <= end)


# ── actions ──────────────────────────────────────────────────────────────────
def _prayer(p: dict) -> str:
    zone, place = _zone_for(p.get("town"), p.get("zone"))
    if not zone:
        return (f"I don't know the JAKIM zone for {place}. Tell me a nearby big town, "
                "or the zone code (like WLY01 or SGR01) from e-solat.gov.my.")
    try:
        day = _fetch_day(zone)
    except Exception as e:
        return f"I couldn't reach JAKIM's prayer-time service just now ({type(e).__name__}). Try again in a moment."
    if not day:
        return f"JAKIM didn't send usable prayer times for {zone} just now."
    line = f"Prayer times today for {place} (JAKIM zone {zone}): {_prayer_line(day)}."
    nxt = _next_prayer(day)
    if nxt:
        line += f" Next: {nxt[0]} at {nxt[1]}."
    return line


def _holidays(p: dict) -> str:
    state = _state_code(p.get("state")) if _text(p.get("state")) else _text(_load_cfg().get("state")) or "14"
    if not state:
        return f"I don't know a Malaysian state called {_text(p.get('state'))}."
    days = p.get("days")
    days = days if isinstance(days, int) and 1 <= days <= 400 else 60
    today = _now().date()
    found = _holidays_between(state, today, today + dt.timedelta(days=days))
    where = _STATE_NAMES.get(state, state)
    if not found:
        return f"No public holidays in {where} in the next {days} days."
    items = "; ".join(f"{d.strftime('%a %d %b')}: {n}" for d, n in found[:12])
    return f"Public holidays in {where}, next {days} days: {items}."


def _today(p: dict) -> str:
    now = _now()
    parts = [f"Today is {now.strftime('%A %d %B %Y')}, {now.strftime('%H:%M')} Malaysian time."]
    state = _text(_load_cfg().get("state")) or "14"
    try:
        hol = _holidays_between(state, now.date(), now.date())
        if hol:
            parts.append(f"It's a public holiday: {hol[0][1]}.")
    except Exception:
        pass
    zone, place = _zone_for(None, None)
    try:
        day = _fetch_day(zone)
        if day:
            if day.get("hijri"):
                parts.append(f"Hijri date {day['hijri']}.")
            nxt = _next_prayer(day)
            if nxt:
                parts.append(f"Next prayer in {place}: {nxt[0]} at {nxt[1]}.")
    except Exception:
        pass
    return " ".join(parts)


def _set_area(p: dict) -> str:
    town, zone_in = _text(p.get("town")), _text(p.get("zone"))
    if not town and not zone_in:
        return "Tell me your town or JAKIM zone code, and I'll remember it."
    zone, place = _zone_for(town, zone_in)
    if not zone:
        return (f"I don't know the JAKIM zone for {place}. Tell me a nearby big town, "
                "or the zone code from e-solat.gov.my.")
    state = _state_code(town) if town else None
    if not state:
        state = "15" if zone == "WLY02" else _ZONE_STATE.get(zone[:3], "14")
    _save_cfg({"zone": zone, "state": state, "town": place})
    return f"Saved: {place}, JAKIM zone {zone}, holidays for {_STATE_NAMES.get(state, state)}."


_ACTIONS = {"prayer": _prayer, "holidays": _holidays, "today": _today, "set_area": _set_area}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        action = _text(p.get("action")).lower() or "today"
        fn = _ACTIONS.get(action)
        if fn is None:
            return "I can give prayer times, holidays, today's date, or save your area."
        # No "Pak Abu: today — done." log line: the window shows any
        # "<name>: ..." line as the assistant speaking, so it appeared in the
        # conversation as an English reply. The answer is spoken anyway.
        return fn(p)
    except Exception as e:                                   # never raise
        return f"Sorry, that didn't work ({type(e).__name__})."
