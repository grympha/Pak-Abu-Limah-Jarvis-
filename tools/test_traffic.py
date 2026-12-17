"""plugins/traffic.py - travel time with live traffic (TomTom).

    python tools/test_traffic.py
Fake network and fake settings: no key, no request, nothing saved.
"""
import json, os, sys
from pathlib import Path
from urllib.parse import unquote
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:400]), flush=True)
    if not ok: fails += 1

try:
    from plugins import traffic as T
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED", flush=True); os._exit(1)

check("plugin_shape", T.PLUGIN["name"] == "traffic" and callable(T.run))
check("settings_declared", {f["key"] for f in T.PLUGIN_SETTINGS["fields"]} >= {"api_key", "home", "work"}
      and next(f for f in T.PLUGIN_SETTINGS["fields"] if f["key"] == "api_key")["type"] == "password")

settings = {}
T._setting = lambda k: settings.get(k, "")
urls, opened = [], []
GEO = {"home address": (3.07, 101.52, "Shah Alam, Selangor"), "klcc": (3.158, 101.712, "KLCC, Kuala Lumpur"),
       "office": (3.11, 101.6, "Petaling Jaya, Selangor")}
def fake_get(url):
    urls.append(url)
    u = unquote(url)
    if "/geocode/" in u:
        q = u.split("/geocode/")[1].split(".json")[0].lower()
        hit = next((v for k, v in GEO.items() if k in q), None)
        res = [] if not hit else [{"position": {"lat": hit[0], "lon": hit[1]}, "address": {"freeformAddress": hit[2]}}]
        return json.dumps({"results": res}).encode()
    if "/calculateRoute/" in u:
        return json.dumps({"routes": [{"summary": {"lengthInMeters": 31200, "travelTimeInSeconds": 3000,
                 "trafficDelayInSeconds": 1080, "noTrafficTravelTimeInSeconds": 1900,
                 "arrivalTime": "2026-12-17T18:42:00+08:00"}}]}).encode()
    raise AssertionError(url)
T._http_get = fake_get
T._open_url = opened.append

# 1. no key: says how to add it, offers the map, sends nothing
r = T.run({"destination": "KLCC"})
check("no_key_explains", "plugin settings" in r.lower() and "TomTom" in r, r)
check("no_key_no_request", urls == [], urls)
T.run({"action": "open_map", "destination": "KLCC", "origin": "home"})
check("map_without_key", opened and "google.com/maps/dir" in opened[-1] and "KLCC" in unquote(opened[-1]), opened)

# 2. with a key: home -> KLCC
settings.update(api_key="TESTKEY123", home="home address", work="office")
r = T.run({"destination": "KLCC"})
check("route_speaks_time", "50 min" in r and "18 min" in r, r)
check("route_names_places", "KLCC" in r, r)
check("route_distance", "31" in r and "km" in r, r)
check("home_is_default_origin", any("home%20address" in u or "home address" in unquote(u) for u in urls), urls)
check("traffic_requested", any("traffic=true" in u for u in urls), urls)
check("malaysia_first", any("countrySet=MY" in u for u in urls if "/geocode/" in u), urls)
check("key_not_in_answer", "TESTKEY123" not in r)

urls.clear()
r = T.run({"destination": "KLCC", "origin": "work"})
check("work_alias", any("office" in unquote(u) for u in urls), urls)
urls.clear()
r = T.run({"destination": "KLCC", "origin": "rumah"})
check("malay_home_alias", any("home address" in unquote(u) for u in urls), urls)

r = T.run({"destination": "nowhere-xyz"})
check("unknown_place", "couldn't find" in r.lower(), r)

settings["home"] = ""
r = T.run({"destination": "KLCC"})
check("no_home_asks", "where" in r.lower() or "home" in r.lower(), r)

def boom(url): raise OSError("network down")
T._http_get = boom
settings["home"] = "home address"
r = T.run({"destination": "KLCC"})
check("network_error_sentence", "network down" in r and "TESTKEY123" not in r, r)

r = T.run({})
check("no_destination_asks", "where" in r.lower(), r)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}", flush=True)
os._exit(1 if fails else 0)
