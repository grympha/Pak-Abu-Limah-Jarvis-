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

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
