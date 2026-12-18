"""No microphone must not drop the Gemini session (it used to reconnect every
3 s all night and spend the whole free quota). main._mic_until_open waits.

    python tools/test_mic_wait.py
"""
import asyncio, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

import main
f = main._mic_until_open

# chosen mic works -> it, no notes
notes, tried = [], []
def ok_open(dev): tried.append(dev); return f"stream:{dev}"
r = asyncio.run(f(ok_open, 5, notes.append, wait=0.01))
check("chosen_mic_used", r == "stream:5" and tried == [5] and not notes, (r, tried, notes))

# chosen fails, default works
notes, tried = [], []
def chosen_bad(dev):
    tried.append(dev)
    if dev is not None: raise OSError("busy")
    return "stream:default"
r = asyncio.run(f(chosen_bad, 5, notes.append, wait=0.01))
check("falls_back_to_default", r == "stream:default" and tried == [5, None], (r, tried))

# nothing works for a while, then a mic is plugged in: waits, says so ONCE, no raise
notes, n = [], {"i": 0}
def none_then_plug(dev):
    n["i"] += 1
    if n["i"] < 9: raise OSError("A device ID has been used that is out of range")
    return "stream:plugged"
try:
    r = asyncio.run(f(none_then_plug, None, notes.append, wait=0.01))
    check("waits_for_a_mic", r == "stream:plugged", r)
except Exception as e:
    check("waits_for_a_mic", False, e)
check("says_no_mic_once", len([x for x in notes if "microphone" in x.lower()]) == 1, notes)

# ── Gemini closing an idle session while there is no mic: wait, don't loop ──
idle = "1008 None. Session closed due to client inactivity."
check("idle_without_mic_waits", main._should_idle(idle, mic_open=False))
check("idle_with_mic_reconnects", not main._should_idle(idle, mic_open=True))
check("other_errors_reconnect", not main._should_idle("1011 internal error", mic_open=False))

# The live loop sees the inactivity close wrapped in a TaskGroup's exception
# group, whose own text is only "unhandled errors in a TaskGroup" - it went on
# reconnecting every ten minutes with no mic (14 times in one evening).
_inner = Exception("1008 None. Session closed due to client inactivity.")
_group = BaseExceptionGroup("unhandled errors in a TaskGroup", [ValueError("x"), _inner])
_text = main._err_text(_group)
check("group_error_text_has_inner", "inactivity" in _text, _text)
check("group_idles_without_mic", main._should_idle(_text, mic_open=False))
check("plain_error_text_unchanged", main._err_text(ValueError("boom")) == "boom")

async def scenario(ready_after, type_after):
    woke = asyncio.Event()
    n = {"i": 0}
    def mic_ready():
        n["i"] += 1
        return ready_after is not None and n["i"] >= ready_after
    if type_after is not None:
        asyncio.get_running_loop().call_later(type_after, woke.set)
    return await asyncio.wait_for(main._idle_until(mic_ready, woke, poll=0.01), 5)
check("idle_ends_when_mic_appears", asyncio.run(scenario(5, None)) == "mic")
check("idle_ends_when_user_types", asyncio.run(scenario(None, 0.1)) == "typed")

# with no mic open the window must not say "listening"
import types as _t
states = []
fake = _t.SimpleNamespace(ui=_t.SimpleNamespace(set_state=states.append), _mic_open=False)
main.JarvisLive._set_listening(fake)
check("no_mic_not_listening", states == ["NO_MIC"], states)
fake._mic_open = True; states.clear()
main.JarvisLive._set_listening(fake)
check("mic_open_listening", states == ["LISTENING"], states)
import json
for lang in ("en", "ms"):
    d = json.loads((ROOT / "locales" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"no_mic_word_{lang}", bool(d.get("ui.word.no_mic")))
msrc = (ROOT / "main.py").read_text(encoding="utf-8")
check("no_bare_listening_left", msrc.count('self.ui.set_state("LISTENING")') == 1,
      msrc.count('self.ui.set_state("LISTENING")'))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
