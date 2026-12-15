"""core/gestures.py — hand gestures through the webcam (MediaPipe, on this PC).

    ✋ open palm, held   -> "stop"   (stop talking)
    ✊ fist, held        -> "mute"   (mute / unmute the microphone)
    ✌ peace, held       -> "clear"  (close the panel in the middle)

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

    def feed(self, landmarks, t: float) -> str | None:
        p = pose(landmarks)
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
    RETRY = 10.0      # seconds between looks for a camera when none is free

    def __init__(self, on_gesture, on_status=None, model_path: Path | None = None,
                 preferred: int | None = None):
        super().__init__(name="gestures", daemon=True)
        self.on_gesture = on_gesture
        self.on_status = on_status or (lambda _t: None)
        self.model_path = Path(model_path or DEFAULT_MODEL)
        self.preferred = preferred
        self._halt = threading.Event()
        self._paused = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def pause(self, on: bool) -> None:
        (self._paused.set if on else self._paused.clear)()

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

        tracker = Tracker()
        cam = None
        t0 = time.monotonic()
        last_ts = -1
        step = 1.0 / self.FPS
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
                action = tracker.feed(hands[0] if hands else None, tick - t0)
                if action:
                    try:
                        self.on_gesture(action)
                    except Exception as e:
                        print(f"[Gestures] action {action} failed: {e}")
                spare = step - (time.monotonic() - tick)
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
