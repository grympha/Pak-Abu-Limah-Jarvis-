"""core/gestures.py: hand poses -> stop / mute / clear, held on purpose, never CONFIRM.

    python tools/test_gestures.py

Synthetic hands only: no camera, no model file.
"""
import os, sys, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

def hand(thumb, index, middle, ring, pinky, dx=0.0, scale=1.0, flip=False):
    """21 (x, y, z) points, image coordinates (y down). True = finger out."""
    def P(x, y):
        x, y = 0.5 + (x - 0.5) * scale + dx, 0.8 + (y - 0.8) * scale
        if flip:   # hand upside down: mirror around the wrist vertically
            y = 0.8 - (y - 0.8)
        return (x, y, 0.0)
    pts = [P(0.5, 0.8)]
    pts += [P(0.42, 0.75), P(0.38, 0.70)] + ([P(0.33, 0.65), P(0.28, 0.60)] if thumb
                                              else [P(0.44, 0.66), P(0.47, 0.63)])
    for x, out in ((0.44, index), (0.49, middle), (0.54, ring), (0.59, pinky)):
        pts.append(P(x, 0.60))
        if out:
            pts += [P(x, 0.50), P(x, 0.44), P(x, 0.38)]
        else:
            pts += [P(x, 0.55), P(x + 0.01, 0.62), P(x + 0.01, 0.66)]
    return pts

try:
    from core import gestures as G
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

# ── poses ────────────────────────────────────────────────────────────────────
check("open_palm", G.pose(hand(1, 1, 1, 1, 1)) == "palm", G.pose(hand(1, 1, 1, 1, 1)))
check("fist", G.pose(hand(0, 0, 0, 0, 0)) == "fist", G.pose(hand(0, 0, 0, 0, 0)))
check("fist_thumb_out_still_fist", G.pose(hand(1, 0, 0, 0, 0)) == "fist")
check("peace", G.pose(hand(0, 1, 1, 0, 0)) == "peace", G.pose(hand(0, 1, 1, 0, 0)))
check("peace_thumb_out", G.pose(hand(1, 1, 1, 0, 0)) == "peace")
check("point_is_nothing", G.pose(hand(0, 1, 0, 0, 0)) is None, G.pose(hand(0, 1, 0, 0, 0)))
check("three_fingers_nothing", G.pose(hand(0, 1, 1, 1, 0)) is None)
check("small_far_hand", G.pose(hand(1, 1, 1, 1, 1, scale=0.4)) == "palm")
check("hand_upside_down", G.pose(hand(1, 1, 1, 1, 1, flip=True)) == "palm")
check("no_hand", G.pose(None) is None and G.pose([]) is None)
check("junk_points", G.pose([(0, 0, 0)] * 5) is None)

# ── holding on purpose ──────────────────────────────────────────────────────
check("actions_map", G.ACTIONS == {"palm": "stop", "fist": "mute", "peace": "clear"}, G.ACTIONS)
check("never_confirm", not any(a in ("confirm", "cancel", "yes", "approve") for a in G.ACTIONS.values()))

T = G.Tracker()
palm, fist, peace = hand(1, 1, 1, 1, 1), hand(0, 0, 0, 0, 0), hand(0, 1, 1, 0, 0)
fired = [T.feed(palm, t / 30) for t in range(0, 15)]          # 0.5 s
check("palm_needs_hold", not any(fired), fired)
fired = [T.feed(palm, t / 30) for t in range(15, 40)]         # to 1.3 s
check("palm_fires_once", [f for f in fired if f] == ["stop"], fired)
fired = [T.feed(palm, t / 30) for t in range(40, 150)]        # keep holding 5 s
check("held_palm_no_repeat", not any(fired), [f for f in fired if f])

T = G.Tracker()
seq = [palm] * 10 + [None] * 2 + [palm] * 10                  # a blink of lost tracking
fired = [T.feed(h, i / 30) for i, h in enumerate(seq)]
check("short_dropout_counts_as_held", "stop" in fired, fired)

T = G.Tracker()
seq = ([palm] * 8 + [fist] * 8) * 6                            # waving around, never steady
fired = [T.feed(h, i / 30) for i, h in enumerate(seq)]
check("flicker_fires_nothing", not any(fired), [f for f in fired if f])

T = G.Tracker()
t = 0.0
out = []
for h, n in ((fist, 45), (None, 20), (fist, 45)):              # mute, let go, mute again
    for _ in range(n):
        out.append(T.feed(h, t)); t += 1 / 30
check("fist_twice_after_release", [f for f in out if f] == ["mute", "mute"], [f for f in out if f])

T = G.Tracker()
t = 0.0; out = []
for h, n in ((palm, 40), (peace, 40)):                          # straight into another pose
    for _ in range(n):
        out.append(T.feed(h, t)); t += 1 / 30
check("cooldown_between_different", [f for f in out if f] == ["stop"], [f for f in out if f])
for _ in range(60):
    out.append(T.feed(peace, t)); t += 1 / 30
check("after_cooldown_next_fires", [f for f in out if f] == ["stop", "clear"], [f for f in out if f])

# ── shared frames ────────────────────────────────────────────────────────────
check("no_frame_when_off", G.latest_frame() is None)
import numpy as np
G._publish(np.zeros((4, 4, 3), dtype=np.uint8))
check("frame_when_fresh", G.latest_frame() is not None)
G._frame["at"] = time.monotonic() - 5
check("stale_frame_dropped", G.latest_frame() is None)

# ── worker: no model file -> clear message, nothing raised ───────────────────
msgs = []
w = G.Worker(on_gesture=lambda a: None, on_status=msgs.append, model_path=Path("no/such/model.task"))
w.start(); w.join(5)
check("missing_model_reported", msgs and "model" in msgs[-1].lower(), msgs)
check("worker_stopped", not w.is_alive())

# ── no camera: say so once, keep looking quietly ────────────────────────────
import core.cameras as CC
class NoCam:
    def __init__(self, *a, **k): self.index = None
    def open(self): return False
    def release(self): pass
CC.Camera = NoCam
if G.DEFAULT_MODEL.is_file():
    msgs = []
    w = G.Worker(on_gesture=lambda a: None, on_status=msgs.append)
    w.RETRY = 0.05
    w.start()
    end = time.monotonic() + 20                 # model load is slow on a busy PC
    while time.monotonic() < end and not msgs:
        time.sleep(0.1)
    time.sleep(0.5); w.stop(); w.join(5)
    nocam = [m for m in msgs if "camera" in m.lower()]
    check("no_camera_said_once", len(nocam) == 1, msgs)
    check("not_on_without_camera", not any("gestures on" in m.lower() for m in msgs), msgs)
else:
    print("  SKIP  no_camera_said_once (hand model not downloaded)")

# ── pointer mode: point, pinch, swipe (folder hologram) ─────────────────────
def shifted(pts, dx=0.0, dy=0.0):
    return [(x + dx, y + dy, z) for x, y, z in pts]

def pinch_hand(dx=0.0, dy=0.0):
    pts = hand(0, 1, 0, 0, 0)
    pts[4] = pts[8]                       # thumb tip on the index tip
    return shifted(pts, dx, dy)

point = hand(0, 1, 0, 0, 0)

def run_pointer(frames, P=None, fps=15):
    P = P or G.Pointer()
    out = []
    for i, h in enumerate(frames):
        out += P.feed(h, i / fps)
    return P, out

P, ev = run_pointer([point] * 10)
xs0 = [e for e in ev if e[0] == "point"][-1]
P, ev = run_pointer([shifted(point, 0.1)] * 10, P)
xs1 = [e for e in ev if e[0] == "point"][-1]
check("point_mirrored", xs1[1] < xs0[1] and 0 <= xs1[1] <= 1 and 0 <= xs1[2] <= 1, (xs0, xs1))
check("point_no_hand", G.Pointer().feed(None, 0.0) == [])

P, ev = run_pointer([point] * 3 + [pinch_hand()] * 10)
check("pinch_once", [e for e in ev if e[0] == "pinch"] == [("pinch",)], ev)
check("pinching_flag", P.pinching)
P, ev = run_pointer([point] * 4 + [pinch_hand()] * 3, P)
check("pinch_again_after_release", [e for e in ev if e[0] == "pinch"] == [("pinch",)], ev)

def sweep(dx0, dx1, dy0, dy1, secs, fps=15):
    n = max(2, int(secs * fps))
    return [shifted(hand(1, 1, 1, 1, 1), dx0 + (dx1 - dx0) * i / (n - 1), dy0 + (dy1 - dy0) * i / (n - 1))
            for i in range(n)]

_, ev = run_pointer(sweep(0.15, -0.15, 0, 0, 0.3) + [None] * 3)
check("swipe_right_mirrored", [e for e in ev if e[0] == "swipe"] == [("swipe", "right")], ev)
_, ev = run_pointer(sweep(-0.15, 0.15, 0, 0, 0.3) + [None] * 3)
check("swipe_left", [e for e in ev if e[0] == "swipe"] == [("swipe", "left")], ev)
_, ev = run_pointer(sweep(0, 0, -0.12, 0.13, 0.3) + [None] * 3)
check("swipe_down", [e for e in ev if e[0] == "swipe"] == [("swipe", "down")], ev)
_, ev = run_pointer(sweep(0.15, -0.15, 0, 0, 1.0))
check("slow_move_no_swipe", not [e for e in ev if e[0] == "swipe"], ev)
_, ev = run_pointer(sweep(0.15, -0.15, 0, 0, 0.3) + sweep(-0.15, 0.15, 0, 0, 0.3))
check("swipe_cooldown", len([e for e in ev if e[0] == "swipe"]) == 1, ev)

fist_thumb = hand(0, 0, 0, 0, 0); fist_thumb[4] = fist_thumb[8]     # thumb resting on the curled index
_, ev = run_pointer([fist_thumb] * 10)
check("fist_thumb_on_index_not_pinch", not [e for e in ev if e[0] == "pinch"], ev)
P, _ = run_pointer([point] * 3 + [pinch_hand()] * 3)
P.feed(None, 1.0)
check("hand_gone_ends_pinch", not P.pinching)

# ── smooth pointer: steady when still, quick when moving, no edge-reaching ──
import random, statistics
random.seed(7)
P = G.Pointer()
xs = []
for i in range(90):                                    # a still hand with camera noise, 30 fps
    jit = shifted(point, random.uniform(-0.006, 0.006), random.uniform(-0.006, 0.006))
    ev = [e for e in P.feed(jit, i / 30) if e[0] == "point"]
    xs.append(ev[-1][1])
check("still_hand_steady", statistics.pstdev(xs[30:]) < 0.0025, statistics.pstdev(xs[30:]))
P = G.Pointer()
for i in range(30):
    P.feed(point, i / 30)
x0 = [e for e in P.feed(point, 1.0) if e[0] == "point"][-1][1]
far = shifted(point, -0.25)                            # a quick move across
xs = [[e for e in P.feed(far, 1.0 + (i + 1) / 30) if e[0] == "point"][-1][1] for i in range(6)]
target = [e for e in G.Pointer().feed(far, 0.0) if e[0] == "point"][-1][1]
check("fast_move_follows", abs(xs[3] - target) < 0.15 * abs(target - x0), (x0, xs, target))
def settle(h):
    P = G.Pointer(); ev = []
    for i in range(40):
        ev = P.feed(h, i / 30)
    return [e for e in ev if e[0] == "point"][-1]
tip_at = lambda x, y: [(px + (x - point[5][0]), py + (y - point[5][1]), z) for px, py, z in point]   # aims by the knuckle
check("reach_right_edge", settle(tip_at(0.12, 0.5))[1] >= 0.98, settle(tip_at(0.12, 0.5)))
check("reach_left_edge", settle(tip_at(0.88, 0.5))[1] <= 0.02, settle(tip_at(0.88, 0.5)))
check("reach_top_bottom", settle(tip_at(0.5, 0.25))[2] <= 0.02 and settle(tip_at(0.5, 0.85))[2] >= 0.98,
      (settle(tip_at(0.5, 0.25)), settle(tip_at(0.5, 0.85))))

# a pinch must not move the pointer: it lands on the tile it was aimed at
P = G.Pointer()
for i in range(20):
    P.feed(point, i / 30)
before = P.pos
def curl(k):                       # index tip curls down toward the thumb as the pinch closes
    h = list(point)
    tip = (point[8][0] - 0.03 * k, point[8][1] + 0.10 * k, 0.0)
    h[8] = tip
    h[4] = (tip[0] - 0.05 * (1 - k), tip[1] + 0.02 * (1 - k), 0.0)
    return h
ev = []
for i in range(20, 30):
    ev += P.feed(curl(min(1.0, (i - 19) / 5)), i / 30)
pts = [e for e in ev if e[0] == "point"]
check("pinch_holds_pointer", ("pinch",) in ev and all(abs(e[1] - before[0]) < 0.01 and abs(e[2] - before[1]) < 0.01 for e in pts),
      (before, pts[:3]))

w = G.Worker(on_gesture=lambda a: None, on_pointer=lambda *e: None, model_path=Path("no/such.task"))
check("idle_rate", abs(w.frame_step() - 1 / 15) < 1e-6, w.frame_step())
w.set_pointer_mode(True)
check("pointer_rate_30", abs(w.frame_step() - 1 / 30) < 1e-6, w.frame_step())

T = G.Tracker()
out = [T.feed(fist, i / 30, pinching=True) for i in range(45)]
check("pinch_never_mutes", not any(out), [f for f in out if f])
T = G.Tracker()
out = [T.feed(fist, i / 30) for i in range(45)]
check("fist_still_mutes", "mute" in out, out)

got, acts = [], []
w = G.Worker(on_gesture=acts.append, on_pointer=lambda *e: got.append(e), model_path=Path("no/such.task"))
for i in range(5):
    w._step([pinch_hand()], i / 15)
check("pointer_off_silent", got == [], got)
w.set_pointer_mode(True)
for i in range(5, 10):
    w._step([pinch_hand()], i / 15)
check("pointer_on_events", ("pinch",) in got and any(e[0] == "point" for e in got), got)
w.set_pointer_mode(False); got.clear()
w._step([point], 1.0)
check("pointer_off_again", got == [], got)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
