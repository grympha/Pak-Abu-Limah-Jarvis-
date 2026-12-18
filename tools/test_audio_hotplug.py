"""A Bluetooth headset connected while Pak Abu runs must be picked up without a
restart. PortAudio reads the device list once, at start-up, so:
  * audio_devices.rescan() makes it read the list again and drops every cache;
  * a change in Windows' devices must hold for two checks before it counts
    (a Bluetooth link flickers while it connects);
  * the "is there a mic yet?" check re-scans first when a change is pending;
  * main starts the watcher and re-scans before it rebuilds the session.

    python tools/test_audio_hotplug.py

Touches no real audio device: sounddevice is replaced.
"""
import os, sys, types
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from core import audio_devices as AD

# ── rescan: PortAudio re-reads the list, caches are dropped ──────────────────
calls = []
fake_sd = types.SimpleNamespace(_terminate=lambda: calls.append("term"),
                                _initialize=lambda: calls.append("init"))
real_sd = sys.modules.get("sounddevice")
sys.modules["sounddevice"] = fake_sd
try:
    AD._cache = {"input": ["Old mic"], "output": ["Old spk"]}
    AD._probe_results[("mme", "output")] = True
    AD._chosen_api["input"] = "directsound"
    ok = AD.rescan()
    check("rescan_reinits_portaudio", calls == ["term", "init"], calls)
    check("rescan_returns_true", ok is True, ok)
    check("rescan_drops_list", AD._cache is None, AD._cache)
    check("rescan_drops_probes", AD._probe_results == {}, AD._probe_results)
    check("rescan_drops_api_choice", AD._chosen_api == {"input": None, "output": None}, AD._chosen_api)

    # pending flag: rescan once, then not again
    calls.clear()
    check("nothing_pending_no_rescan", AD.rescan_if_pending() is False and calls == [], calls)
    AD.mark_changed()
    check("pending_rescans", AD.rescan_if_pending() is True and calls == ["term", "init"], calls)
    calls.clear()
    check("pending_cleared", AD.rescan_if_pending() is False and calls == [], calls)

    # a failing PortAudio must not raise
    def boom(): raise OSError("PortAudio not initialized")
    sys.modules["sounddevice"] = types.SimpleNamespace(_terminate=boom, _initialize=boom)
    try:
        check("rescan_never_raises", AD.rescan() is False)
    except Exception as e:
        check("rescan_never_raises", False, e)
finally:
    if real_sd is not None:
        sys.modules["sounddevice"] = real_sd
    else:
        sys.modules.pop("sounddevice", None)

# ── the change gate: two equal readings of a new set before it counts ───────
g = AD.ChangeGate(settle=2)
A, B, C = frozenset({"spk"}), frozenset({"spk", "bt"}), frozenset({"spk", "bt", "bt-mic"})
check("first_reading_is_baseline", g.feed(A) is False)
check("same_set_no_change", g.feed(A) is False)
check("new_set_once_waits", g.feed(B) is False)
check("still_flickering_waits", g.feed(C) is False)
check("new_set_held_counts", g.feed(C) is True)
check("fires_once", g.feed(C) is False)
g2 = AD.ChangeGate(settle=2); g2.feed(A); g2.feed(B)
check("return_to_baseline_cancels", g2.feed(A) is False and g2.feed(A) is False)
check("unreadable_ignored", AD.ChangeGate(settle=2).feed(None) is False)

# ── a missing saved device is reported once, not on every idle check ────────
import io, contextlib
sys.modules["sounddevice"] = types.SimpleNamespace(
    query_devices=lambda: [], query_hostapis=lambda: [],
    _terminate=lambda: None, _initialize=lambda: None)
_orig_list = AD.list_devices
AD.list_devices = lambda kind: []
try:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        for _ in range(5):
            AD.resolve("Headset (Gone)", "input")
    check("missing_device_told_once", out.getvalue().count("cannot be opened") == 1,
          out.getvalue())
    AD.rescan()
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        AD.resolve("Headset (Gone)", "input")
    check("told_again_after_device_change", out.getvalue().count("cannot be opened") == 1,
          out.getvalue())
finally:
    AD.list_devices = _orig_list
    if real_sd is not None:
        sys.modules["sounddevice"] = real_sd
    else:
        sys.modules.pop("sounddevice", None)

# ── main: the mic check re-scans first; the watcher is wired ────────────────
import main
order = []
_orig = AD.rescan_if_pending
AD.rescan_if_pending = lambda: order.append("rescan") or False
_orig_stream = main.sd.InputStream
class _S:
    def __init__(self, **k): order.append("open")
    def close(self): pass
main.sd.InputStream = _S
_orig_resolve = AD.resolve
AD.resolve = lambda name, kind: None
try:
    check("mic_ready_true", main._mic_ready() is True)
    check("mic_ready_rescans_first", order[:2] == ["rescan", "open"], order)
finally:
    AD.rescan_if_pending = _orig
    main.sd.InputStream = _orig_stream
    AD.resolve = _orig_resolve

src = (ROOT / "main.py").read_text(encoding="utf-8")
check("main_starts_watcher", "audio_devices.watch(" in src)
check("main_rescans_before_connect", src.find("audio_devices.rescan_if_pending",
                                              src.find("async def run(")) > 0)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
