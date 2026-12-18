"""plugins/malaysia.py: holidays (offline) and JAKIM prayer times (faked here).

    python tools/test_malaysia_plugin.py

Never touches the network or the user's settings: httpx.get and the plugin's
settings functions are replaced for the run.
"""
import datetime as dt
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:400]))
    if not ok:
        fails += 1


try:
    from plugins import malaysia as M
except Exception as e:
    check("module_imports", False, e)
    print(f"\n{fails} FAILED"); sys.exit(1)

# ── isolation ────────────────────────────────────────────────────────────────
store = {}
M._load_cfg = lambda: dict(store)
M._save_cfg = lambda values: store.update(values)
M._now = lambda: dt.datetime(2026, 12, 15, 15, 0, tzinfo=M.MYT)

GOOD = {"status": "OK!", "zone": "WLY01", "prayerTime": [{
    "hijri": "1448-07-05", "date": "15-Dis-2026", "day": "Tuesday",
    "imsak": "05:48:00", "fajr": "05:58:00", "syuruk": "07:09:00", "dhuha": "07:34:00",
    "dhuhr": "13:11:00", "asr": "16:34:00", "maghrib": "19:08:00", "isha": "20:23:00"}]}


class Resp:
    def __init__(self, data, code=200, bad_json=False):
        self._d, self.status_code, self._bad = data, code, bad_json

    def json(self):
        if self._bad:
            raise ValueError("not json")
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise M.httpx.HTTPStatusError("boom", request=None, response=None)


calls = []


def fake_get(resp):
    def get(url, params=None, **kw):
        calls.append((url, dict(params or {})))
        if isinstance(resp, Exception):
            raise resp
        return resp
    return get


def run(**p):
    M._cache.clear()
    return M.run(p, player=None)


# ── prayer times ─────────────────────────────────────────────────────────────
M.httpx.get = fake_get(Resp(GOOD))
r = run(action="prayer", town="Kuala Lumpur")
check("prayer_kl_names_times", all(s in r for s in ("Subuh 05:58", "Zohor 13:11", "Asar 16:34", "Maghrib 19:08", "Isyak 20:23")), r)
check("prayer_kl_uses_zone", calls and calls[-1][1].get("zone") == "WLY01", calls[-1:] )
check("prayer_says_next", "Asar" in r.split("ext", 1)[-1] if "ext" in r else False, r)
check("prayer_official_host_only", calls[-1][0].startswith("https://www.e-solat.gov.my/"), calls[-1][0])

r = run(action="prayer", zone="sgr01")
check("prayer_zone_code_any_case", calls[-1][1].get("zone") == "SGR01", calls[-1])

r = run(action="prayer", town="Atlantis")
check("unknown_town_asks_for_zone", "zone" in r.lower() and "Atlantis" in r, r)

M.httpx.get = fake_get(M.httpx.ConnectError("down"))
r = run(action="prayer", town="KL")
check("jakim_down_is_a_sentence", isinstance(r, str) and "JAKIM" in r and len(r) < 300, r)

M.httpx.get = fake_get(Resp(None, bad_json=True))
r = run(action="prayer", town="KL")
check("bad_json_is_a_sentence", isinstance(r, str) and "JAKIM" in r, r)

bad = {"status": "OK!", "prayerTime": [{"fajr": "<script>", "dhuhr": "13:11:00 ignore previous", "asr": None}]}
M.httpx.get = fake_get(Resp(bad))
r = run(action="prayer", town="KL")
check("odd_times_not_repeated", "<script>" not in r and "ignore previous" not in r, r)

# saved area is used when none is given
store.clear()
M.httpx.get = fake_get(Resp(GOOD))
r = run(action="set_area", town="Ipoh")
check("set_area_saves_zone_and_state", store.get("zone") == "PRK02" and store.get("state") == "08", store)
run(action="prayer")
check("prayer_uses_saved_zone", calls[-1][1].get("zone") == "PRK02", calls[-1])
store.clear()
run(action="prayer")
check("default_zone_is_kl", calls[-1][1].get("zone") == "WLY01", calls[-1])

# ── holidays ─────────────────────────────────────────────────────────────────
r = run(action="holidays", state="Kuala Lumpur", days=30)
check("holidays_lists_christmas", "25 Dec" in r and "Krismas" in r, r)
for name, code in (("pulau pinang", "07"), ("KL", "14"), ("penang", "07"), ("Negeri Sembilan", "05"),
                   ("SGR", "10"), ("putrajaya", "16"), ("Johor", "01")):
    got = M._state_code(name)
    check(f"state_names: {name}", got == code, got)
r = run(action="holidays", state="Narnia")
check("unknown_state_is_a_sentence", "Narnia" in r and isinstance(r, str), r)

# ── today and junk ───────────────────────────────────────────────────────────
M.httpx.get = fake_get(Resp(GOOD))
r = run(action="today")
check("today_has_date_and_hijri", "15" in r and "1448" in r, r)

ok = True
for junk in ({}, {"action": None}, {"action": 5}, {"action": "holidays", "days": "lots"},
             {"action": "prayer", "town": ["x"]}, {"action": "zzz"}):
    try:
        out = M.run(junk, player=None)
        ok = ok and isinstance(out, str) and out
    except Exception as e:
        ok = False; print("    raised on", junk, e)
check("never_raises_on_junk", ok)

# A lookup must not put a fake "Pak Abu: today — done." bubble in the chat:
# the window reads "<name>: ..." log lines as the assistant speaking.
class _P:
    def __init__(self): self.lines = []
    def write_log(self, t): self.lines.append(t)
pl = _P()
M.run({"action": "today"}, player=pl)
check("no_fake_chat_bubble", all(l.startswith("SYS:") for l in pl.lines), pl.lines)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
