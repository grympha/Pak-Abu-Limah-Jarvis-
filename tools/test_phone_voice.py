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
check("server_uses_phone_voice", "self.phone_voice.serve(" in srv)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
