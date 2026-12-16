"""Limah's spoken reply goes to the phone too (dashboard/phone_voice.py).

    python tools/test_phone_voice.py
"""
import asyncio, os, sys, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

try:
    from dashboard.phone_voice import PhoneVoice
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)


class FakeWS:
    def __init__(self, broken=False):
        self.got, self.broken = [], broken
    async def send_bytes(self, b):
        if self.broken: raise RuntimeError("gone")
        self.got.append(b)
    async def send_json(self, m):
        if self.broken: raise RuntimeError("gone")
        self.got.append(m)


async def main():
    pv = PhoneVoice(maxsize=5)
    # 1. nobody listening: nothing happens, nothing raises
    pv.push(b"x" * 10)
    check("idle_when_no_phone", not pv.active)

    # 2. chunks arrive in order
    ws = FakeWS()
    task = asyncio.create_task(pv.serve(ws))
    await asyncio.sleep(0.05)
    check("active_with_phone", pv.active)
    for i in range(3):
        pv.push(bytes([i]) * 4)
    await asyncio.sleep(0.1)
    check("in_order", ws.got == [b"\0" * 4, b"\1" * 4, b"\2" * 4], ws.got)

    # 3. pushed from another thread (the voice loop may not be this one)
    th = threading.Thread(target=pv.push, args=(b"T" * 4,)); th.start(); th.join()
    await asyncio.sleep(0.1)
    check("from_other_thread", ws.got[-1] == b"T" * 4, ws.got[-1:])

    # 4. flush drops what is queued and tells the phone to stop
    ws.got.clear()
    pv._loop.call_soon(lambda: None)
    for c in (b"a", b"b", b"c"):
        pv._queues[ws].put_nowait(c)          # queued but not yet sent
    pv.flush()
    await asyncio.sleep(0.1)
    check("flush_drops_queued", b"a" not in ws.got and {"type": "flush"} in ws.got, ws.got)

    # 5. a full queue drops audio instead of blocking
    for _ in range(50):
        pv._queues[ws].put_nowait(b"z") if not pv._queues[ws].full() else None
    pv.push(b"overflow")                       # must not raise
    check("full_queue_drops", True)
    await asyncio.sleep(0.1)

    # 6. stopping the phone ends its writer and forgets it
    task.cancel()
    try: await task
    except asyncio.CancelledError: pass
    check("forgotten_after_stop", not pv.active)

    # 7. a dead connection is dropped
    bad = FakeWS(broken=True)
    t2 = asyncio.create_task(pv.serve(bad))
    await asyncio.sleep(0.05)
    pv.push(b"q")
    await asyncio.sleep(0.1)
    check("dead_phone_dropped", not pv.active and t2.done())

asyncio.run(main())

# the voice loop hands its audio over, and the phone page plays it
main_src = (ROOT / "main.py").read_text(encoding="utf-8")
check("main_pushes_audio", "self._to_phone(_audio_data)" in main_src and "pv.push(pcm)" in main_src)
check("main_flushes_on_interrupt", main_src.count("self._phone_stop()") >= 2 and "pv.flush()" in main_src)
app = (ROOT / "dashboard/static/app.html").read_text(encoding="utf-8")
check("page_plays_audio", "function _playReply" in app and "'flush'" in app)
check("page_holds_mic_while_speaking", "_speakingUntil" in app)
srv = (ROOT / "dashboard/server.py").read_text(encoding="utf-8")


# her voice has its own socket, so it plays for typed messages too, and once
import time as _t, threading as _th, warnings as _w; _w.filterwarnings("ignore")
from fastapi.testclient import TestClient
from dashboard.server import DashboardServer
_d = DashboardServer(); _c = TestClient(_d.app)
_tok = _c.post("/login", json={"pin": _d.new_key()}).json()["token"]
try:
    with _c.websocket_connect(f"/ws/phone-speaker?token={_tok}") as spk:
        _t.sleep(0.3)
        check("speaker_registers", _d.phone_voice.active)
        _th.Thread(target=_d.phone_voice.push, args=(b"\x01\x02" * 50,)).start()
        check("speaker_gets_voice_without_mic", spk.receive_bytes() == b"\x01\x02" * 50)
        with _c.websocket_connect(f"/ws/phone-audio?token={_tok}") as mic:
            _t.sleep(0.3)
            check("mic_does_not_double_the_voice", len(_d.phone_voice._queues) == 1, len(_d.phone_voice._queues))
            mic.send_bytes(b"\x00" * 64); _t.sleep(0.2)
            check("mic_still_goes_up", _d._phone_audio_queue.qsize() >= 1)
except Exception as e:
    check("speaker_socket_exists", False, e)
try:
    with _c.websocket_connect("/ws/phone-speaker?token=nope") as bad:
        bad.receive_bytes()
    check("speaker_refuses_bad_login", False)
except Exception:
    check("speaker_refuses_bad_login", True)
app = (ROOT / "dashboard/static/app.html").read_text(encoding="utf-8")
check("page_opens_speaker", "/ws/phone-speaker" in app and "function _speaker" in app)
check("page_has_mute", 'id="spk-btn"' in app and "pakabu_voice" in app)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
