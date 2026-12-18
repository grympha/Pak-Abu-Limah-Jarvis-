"""core/gestures.py — hand gestures through the webcam (MediaPipe, on this PC).

    ✋ open palm, held   -> "stop"   (stop talking)
    ✊ fist, held        -> "mute"   (mute / unmute the microphone)
    ✌ peace, held       -> "clear"  (close the panel in the middle)

While the folder hologram is open the window turns on POINTER MODE, and then
also (core: Pointer):
    ☝ point             -> the ring follows the index knuckle (steady through a pinch)
    🤏 pinch             -> pick (once per pinch)
    ⇆ ⇣ quick swipe      -> left / right / down (once, with a gap after)
Out of pointer mode none of these fire.

Nothing else, and never CONFIRM: an accidental wave must not approve a risky
action (core/confirm.py takes only a press). A pose fires once it has been
held for a moment, once per hold, with a cooldown between gestures, so a hand
moving past the camera does nothing.

pose(landmarks)    one frame -> "palm" | "fist" | "peace" | None
Tracker            frames over time -> an action, once, when held on purpose
Worker             the camera thread: frames -> MediaPipe -> Tracker -> callback
latest_frame()     the newest camera frame while gestures run, so a webcam
                   snapshot can use it instead of opening the busy camera

The camera frames stay on this machine; nothing here sends them anywhere.
The Worker never touches Qt: it calls on_gesture / on_status, and the window
turns those into signals.
"""
from __future__ import annotations

import math
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = ROOT / "models" / "hand_landmarker.task"
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")

ACTIONS = {"palm": "stop", "fist": "mute", "peace": "clear"}
HOLD = {"palm": 0.7, "fist": 0.9, "peace": 0.8}   # seconds held before it counts
GAP = 0.25        # tracking may drop out this long without breaking a hold
RELEASE = 0.4     # the pose must be gone this long before it can fire again
COOLDOWN = 2.0    # seconds between any two gestures

# pointer mode (folder hologram)
PINCH_ON = 0.28     # thumb tip to index tip, in palm lengths: closer = pinching
PINCH_OFF = 0.42    # ...and farther than this = let go (hysteresis)
SWIPE_DIST = 0.22   # the wrist moves this much of the frame...
SWIPE_TIME = 0.45   # ...within this many seconds
SWIPE_GAP = 0.8     # seconds before another swipe can count
# pointer smoothing (a "one euro" filter): heavy while the hand is still, so the
# ring does not shake, and light while it moves, so the ring does not lag
EURO_MIN_CUTOFF = 1.0   # Hz, the smoothing for a still hand
EURO_BETA = 4.0         # how fast smoothing falls away as the hand speeds up
EURO_D_CUTOFF = 1.0     # Hz, smoothing of the speed estimate itself
# the part of the camera picture that maps to the whole hologram: reaching an
# edge tile needs a comfortable move, not the edge of the camera's view
# (measured at the index knuckle, which aims the pointer: it stays put while the
# fingertips close for a pinch, so a pinch lands where it was aimed)
REACH_X = (0.12, 0.88)
REACH_Y = (0.25, 0.85)
PINCH_REACH = 1.1   # index tip at least this many palm lengths from the wrist:
                    # a fist with the thumb resting on the curled index is not a pinch

_TIPS = (8, 12, 16, 20)
_PIPS = (6, 10, 14, 18)


def _d(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _xy(p):
    if hasattr(p, "x"):
        return (float(p.x), float(p.y))
    return (float(p[0]), float(p[1]))


def _finger(pts, tip, pip) -> bool | None:
    """True out, False folded, None in between (half-curled: no decision)."""
    w = pts[0]
    r = _d(w, pts[tip]) / max(_d(w, pts[pip]), 1e-6)
    if r > 1.2:
        return True
    if r < 0.95:
        return False
    return None


def pose(landmarks) -> str | None:
    """'palm', 'fist' or 'peace' for one frame's 21 hand points, else None.
    Uses distances from the wrist only, so it works at any size, angle or
    distance from the camera."""
    if not landmarks or len(landmarks) < 21:
        return None
    try:
        pts = [_xy(p) for p in landmarks[:21]]
    except Exception:
        return None
    palm = _d(pts[0], pts[9])
    if palm < 1e-4:
        return None
    f = [_finger(pts, t, p) for t, p in zip(_TIPS, _PIPS)]
    thumb_out = _d(pts[4], pts[5]) > 0.55 * palm
    if f == [True, True, True, True] and thumb_out:
        return "palm"
    if f == [False, False, False, False]:
        return "fist"
    if f == [True, True, False, False]:
        return "peace"
    return None


class Tracker:
    """Turns a stream of frames into actions, each one deliberate."""

    def __init__(self):
        self.cur: str | None = None
        self.since = 0.0
        self.last_seen = -1e9
        self.latched: str | None = None
        self.last_fire = -1e9

    def feed(self, landmarks, t: float, pinching: bool = False) -> str | None:
        p = pose(landmarks)
        if pinching and p == "fist":         # a held pinch curls the hand: it is not "mute"
            p = None
        if p is None:
            if self.cur is not None and t - self.last_seen <= GAP:
                return None                       # a blink of lost tracking
            self.cur = None
            if self.latched is not None and t - self.last_seen >= RELEASE:
                self.latched = None
            return None
        if p != self.cur:
            self.cur, self.since = p, t
            if self.latched is not None and self.latched != p:
                self.latched = None
        self.last_seen = t
        if self.latched == p:
            return None
        if t - self.since >= HOLD[p] and t - self.last_fire >= COOLDOWN:
            self.latched, self.last_fire = p, t
            return ACTIONS[p]
        return None


class _OneEuro:
    """One-dimensional one euro filter (Casiez et al., 2012)."""

    def __init__(self):
        self.x = self.dx = None
        self.t = None

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x: float, t: float) -> float:
        if self.x is None or self.t is None or t <= self.t:
            self.x, self.dx, self.t = x, 0.0, t
            return x
        dt = t - self.t
        self.t = t
        a_d = self._alpha(EURO_D_CUTOFF, dt)
        self.dx = self.dx + a_d * ((x - self.x) / dt - self.dx)
        a = self._alpha(EURO_MIN_CUTOFF + EURO_BETA * abs(self.dx), dt)
        self.x = self.x + a * (x - self.x)
        return self.x


def _reach(v: float, span) -> float:
    return min(1.0, max(0.0, (v - span[0]) / (span[1] - span[0])))


class Pointer:
    """Pointer mode: frames -> ("point", x, y), ("pinch",), ("swipe", dir).

    x, y are 0..1 with x MIRRORED, so moving the hand to the user's right
    moves the ring right. A pinch is reported once until the fingers part;
    a swipe once, then not again for SWIPE_GAP seconds."""

    def __init__(self):
        self.pos: tuple | None = None
        self._fx, self._fy = _OneEuro(), _OneEuro()
        self.pinching = False
        self._hist: list = []
        self._last_swipe = -1e9

    def feed(self, landmarks, t: float) -> list:
        if not landmarks or len(landmarks) < 21:
            self._hist.clear()
            self.pinching = False                # the hand left: the pinch is over
            return []
        try:
            pts = [_xy(p) for p in landmarks[:21]]
        except Exception:
            return []
        palm = _d(pts[0], pts[9])
        if palm < 1e-4:
            return []
        out = []
        gap = _d(pts[4], pts[8]) / palm
        pinched = False
        reach = _d(pts[0], pts[8]) / palm
        if not self.pinching and gap < PINCH_ON and reach > PINCH_REACH:
            self.pinching = pinched = True
        elif self.pinching and gap > PINCH_OFF:
            self.pinching = False
        aim = pts[5]                          # index knuckle: still while the fingers pinch
        nx, ny = _reach(1.0 - aim[0], REACH_X), _reach(aim[1], REACH_Y)
        self.pos = (min(1.0, max(0.0, self._fx(nx, t))), min(1.0, max(0.0, self._fy(ny, t))))
        out.append(("point", self.pos[0], self.pos[1]))
        if pinched:
            out.append(("pinch",))
            self._hist.clear()
            return out
        if self.pinching:
            return out
        wx, wy = 1.0 - pts[0][0], pts[0][1]
        self._hist.append((t, wx, wy))
        self._hist = [h for h in self._hist if t - h[0] <= SWIPE_TIME]
        if t - self._last_swipe >= SWIPE_GAP and len(self._hist) >= 2:
            dx, dy = wx - self._hist[0][1], wy - self._hist[0][2]
            way = None
            if abs(dx) >= SWIPE_DIST and abs(dx) > abs(dy):
                way = "right" if dx > 0 else "left"
            elif dy >= SWIPE_DIST and dy > abs(dx):
                way = "down"
            if way:
                out.append(("swipe", way))
                self._last_swipe = t
                self._hist.clear()
        return out


# ── the newest frame, shared ─────────────────────────────────────────────────
_frame_lock = threading.Lock()
_frame = {"img": None, "at": 0.0}


def _publish(img) -> None:
    with _frame_lock:
        _frame["img"], _frame["at"] = img, time.monotonic()


def latest_frame(max_age: float = 1.0):
    """The newest BGR frame while gestures run (a copy), else None."""
    with _frame_lock:
        img, at = _frame["img"], _frame["at"]
    if img is None or time.monotonic() - at > max_age:
        return None
    return img.copy()


class Worker(threading.Thread):
    """Camera -> MediaPipe hand landmarks -> Tracker -> on_gesture(action).

    on_status(text) reports starting, stopping and anything that went wrong,
    in one sentence. pause(True) lets go of the camera (the live camera view
    wants it); pause(False) takes it back."""

    FPS = 15
    POINTER_FPS = 30        # while pointing at the hologram: a ring that moves every 33 ms
    RETRY = 10.0      # seconds between looks for a camera when none is free

    def __init__(self, on_gesture, on_status=None, model_path: Path | None = None,
                 preferred: int | None = None, on_pointer=None):
        super().__init__(name="gestures", daemon=True)
        self.on_gesture = on_gesture
        self.on_status = on_status or (lambda _t: None)
        self.on_pointer = on_pointer
        self._pointer_on = threading.Event()
        self._tracker = Tracker()
        self._pointer = Pointer()
        self.model_path = Path(model_path or DEFAULT_MODEL)
        self.preferred = preferred
        self._halt = threading.Event()
        self._paused = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def pause(self, on: bool) -> None:
        (self._paused.set if on else self._paused.clear)()

    def frame_step(self) -> float:
        return 1.0 / (self.POINTER_FPS if self._pointer_on.is_set() else self.FPS)

    def set_pointer_mode(self, on: bool) -> None:
        """Point, pinch and swipes on (folder hologram open) or off."""
        if on:
            self._pointer = Pointer()
            self._pointer_on.set()
        else:
            self._pointer_on.clear()

    def _step(self, hands, t: float) -> None:
        """One frame's hands -> held-pose actions, and pointer events in pointer mode."""
        h = hands[0] if hands else None
        pinching = False
        if self._pointer_on.is_set() and self.on_pointer is not None:
            for ev in self._pointer.feed(h, t):
                try:
                    self.on_pointer(*ev)
                except Exception as e:
                    print(f"[Gestures] pointer {ev[0]} failed: {e}")
            pinching = self._pointer.pinching
        action = self._tracker.feed(h, t, pinching=pinching)
        if action:
            try:
                self.on_gesture(action)
            except Exception as e:
                print(f"[Gestures] action {action} failed: {e}")

    def _say(self, text: str) -> None:
        try:
            self.on_status(text)
        except Exception as e:
            print(f"[Gestures] status not shown: {e}")

    def run(self) -> None:
        if not self.model_path.is_file():
            self._say(f"Hand gestures need MediaPipe's hand model file, not found at "
                      f"{self.model_path}.")
            return
        try:
            import cv2
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions
            from mediapipe.tasks.python.vision import (HandLandmarker, HandLandmarkerOptions,
                                                       RunningMode)
            from core.cameras import Camera
        except Exception as e:
            self._say(f"Hand gestures could not start: {type(e).__name__}: {e}")
            return
        try:
            landmarker = HandLandmarker.create_from_options(HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(self.model_path)),
                running_mode=RunningMode.VIDEO, num_hands=1,
                min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6,
                min_tracking_confidence=0.5))
        except Exception as e:
            self._say(f"Hand gestures could not load the hand model: {e}")
            return

        cam = None
        t0 = time.monotonic()
        last_ts = -1
        missing_said = False
        on_said = False
        try:
            while not self._halt.is_set():
                if self._paused.is_set():
                    if cam is not None:
                        cam.release()
                        cam = None
                        _publish(None)
                    self._halt.wait(0.2)
                    continue
                if cam is None:
                    cam = Camera(self.preferred, fast=True, want=(640, 480, 30))
                    if not cam.open():
                        cam = None
                        if not missing_said:      # once, then look again quietly
                            try:
                                from core.cameras import in_use_by
                                holder = in_use_by()
                            except Exception:
                                holder = ""
                            self._say(f"Hand gestures: the camera is in use by {holder}; I'll start "
                                      f"when it is free." if holder else
                                      "Hand gestures: no camera found. Plug in a webcam and I'll "
                                      "start by myself.")
                            missing_said = True
                        self._halt.wait(self.RETRY)
                        continue
                    if not on_said:
                        self._say("Hand gestures on: open palm = stop, fist = mute, peace = clear.")
                        on_said = True
                    missing_said = False
                tick = time.monotonic()
                frame = cam.read()
                if frame is None:
                    self._halt.wait(0.05)
                    continue
                _publish(frame)
                ts = int((tick - t0) * 1000)
                if ts <= last_ts:
                    ts = last_ts + 1
                last_ts = ts
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                res = landmarker.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
                hands = getattr(res, "hand_landmarks", None) or []
                self._step(hands, tick - t0)
                spare = self.frame_step() - (time.monotonic() - tick)
                if spare > 0:
                    self._halt.wait(spare)
        except Exception as e:
            self._say(f"Hand gestures stopped: {type(e).__name__}: {e}")
        finally:
            if cam is not None:
                cam.release()
            _publish(None)
            try:
                landmarker.close()
            except Exception:
                pass
