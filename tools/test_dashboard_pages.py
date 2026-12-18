"""Phone pages in the Pak Abu style (dashboard/static/*.html).

    python tools/test_dashboard_pages.py
"""
import os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

try:
    from dashboard.server import fill_page
except Exception as e:
    check("fill_page_exists", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

login = (ROOT / "dashboard/static/login.html").read_text(encoding="utf-8")
app   = (ROOT / "dashboard/static/app.html").read_text(encoding="utf-8")

# 1. every element the page scripts reach for is still there
for page, html, ids in (
        ("login", login, ["card", "key", "err", "reconnecting"]),
        ("app", app, ["toast", "pill", "st", "enc", "feed", "inp", "file-inp", "mic-btn", "wake"])):
    missing = [i for i in ids if f'id="{i}"' not in html]
    check(f"{page}_ids_kept", not missing, missing)
for fn in ("doLogin", "shake"):
    check(f"login_has_{fn}", f"function {fn}" in login)
for fn in ("doSend", "doWake", "doMic", "_stopVoice", "_encrypt", "_uploadFile", "_onFileReceived"):
    check(f"app_has_{fn}", f"function {fn}" in app)

# 2. the old look is gone
for page, html in (("login", login), ("app", app)):
    check(f"{page}_no_jarvis_logo", "<em>J</em>ARVIS" not in html)
    check(f"{page}_no_indigo", "#6366f1" not in html.lower())
check("login_no_flags_tip", "chrome://flags" not in login)

# 3. name and emblem filled in, safely
out = fill_page(app, "Limah", "pendekar")
check("name_filled", "__NAME__" not in out and "Limah" in out)
check("emblem_filled", "__EMBLEM__" not in out and 'data-emblem="pendekar"' in out)
evil = fill_page(login, '<script>x</script>"', "keris")
check("name_escaped", "<script>x</script>\"" not in evil and "&lt;script&gt;" in evil)
check("bad_emblem_is_keris", 'data-emblem="keris"' in fill_page(login, "A", "face"))
check("login_filled_too", "__NAME__" not in fill_page(login, "Limah", "keris"))

# 4. the phone takes exactly as many characters as the PC key has
from dashboard.server import DashboardServer, KEY_LEN
real = DashboardServer().new_key()
page = fill_page(login, "Limah", "keris")
check("key_len_matches_pc", len(real) == KEY_LEN, (real, KEY_LEN))
check("login_maxlength_is_key_len", f'maxlength="{KEY_LEN}"' in page, re.findall(r'maxlength="\d+"', page))
check("login_no_hardcoded_6", "length < 6" not in login and "length === 6" not in login and "6-character" not in login)
check("keylen_filled", "__KEYLEN__" not in page)

# 5. the reply socket comes back by itself after the phone sleeps or the link drops
check("app_reconnects", "function _connect" in app and "setTimeout(_connect" in app)
check("app_reconnects_on_return", "visibilitychange" in app and "'online'" in app)
check("app_expired_goes_to_login", "4001" in app and "location.replace('/login')" in app)
check("app_skips_replayed", "_seen" in app)
check("app_no_dead_end", "refresh to reconnect" not in app)

import asyncio as _aio
_d = DashboardServer()
_aio.run(_d.broadcast({"type": "sys", "text": "hi"}))
_aio.run(_d.broadcast({"type": "log", "speaker": "jarvis", "text": "x", "ts": "keep"}))
check("server_stamps_every_entry", all(h.get("ts") for h in _d._history) and _d._history[-1]["ts"] == "keep", _d._history)

# 6. an expired login is told so (4001), not just dropped, so the page can sign in again
import warnings; warnings.filterwarnings("ignore")
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
_c = TestClient(DashboardServer().app)
# A browser only sees 4001 if the socket was accepted first; refused before
# that, it reports a bare 1006. So: accepted, THEN closed with 4001.
_stage, _code = "connect", None
try:
    _ctx = _c.websocket_connect("/ws?token=expired")
    _w = _ctx.__enter__()
    _stage = "open"
    _w.receive_json()
except WebSocketDisconnect as e:
    _code = e.code
check("expired_login_gets_4001", _stage == "open" and _code == 4001, (_stage, _code))

# 7. the phone follows the desktop KL screen: teal glass over the night city
for page, html in (("login", login), ("app", app)):
    low = html.lower()
    check(f"{page}_kl_jade", "#4fe3d0" in low)
    check(f"{page}_kl_night_bg", "#04161d" in low)
    check(f"{page}_no_teak", "#160d07" not in low and "repeating-linear-gradient(90deg, #1a0f08" not in low)
    check(f"{page}_has_city", 'id="city"' in html)
    check(f"{page}_kl_theme_color", '<meta name="theme-color" content="#04161d">' in html)
check("app_has_greeting", all(f'id="{i}"' in app for i in ("hello", "role", "when")))
check("app_has_conversation_panel", 'class="panel"' in app and "CONVERSATION" in app.upper())
check("app_chips_match_desktop", "Summarise my day" in app and "Ringkaskan hari saya" in app
      and "Malaysia news today" in app)
check("app_chips_show_more", "mask-image: linear-gradient(90deg" in app)
check("app_ready_line", "ready to help" in app and "sedia membantu" in app)
user = fill_page(app, "Limah", "keris", "Grympha")
check("user_filled", "__USER__" not in user and "Grympha" in user)
check("user_optional", "__USER__" not in fill_page(app, "Limah", "keris"))
check("user_escaped", "<b>x" not in fill_page(app, "Limah", "keris", "<b>x"))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
