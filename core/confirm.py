"""
core/confirm.py — a confirmation the model cannot forge.

THE PROBLEM WITH THE OLD GATE
    computer_settings guarded shutdown and restart like this:

        confirmed = str(params.get("confirmed", "")).lower()
        if confirmed not in ("yes", "true", "1", "confirm"):
            return "Please confirm by calling again with confirmed=yes."

    `confirmed` is a tool parameter, which means the *model* writes it. Nothing
    stops it from sending confirmed=yes on the first call, and nothing checks
    that a human was ever involved. It is a convention, not a gate — and its
    coverage was two actions, so deleting files and switching off the WiFi the
    assistant is talking over went through with no gate at all.

THE DESIGN HERE
    The confirmation token is issued by the *interface*, never by the model:

      1. An action calls `request(...)` with a callable that does the real work.
      2. This module hands the UI a banner with CONFIRM / CANCEL and returns
         IMMEDIATELY with a sentence for the model to say out loud.
      3. If — and only if — the user presses CONFIRM, the UI calls `resolve()`,
         which runs the stored callable off the Qt thread.

    Nothing blocks. The model keeps talking while the banner is up, so this
    costs no latency at all; in fact it is cheaper than the old gate, which
    burned two tool round trips (reject, then re-call) on every shutdown.

WHAT BELONGS HERE AND WHAT DOES NOT
    Only genuinely irreversible things. Anything that can be reversed should be
    done at once and pushed onto core/undo.py instead — undo is faster than a
    question, and an assistant that asks before every action is one nobody uses.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Optional

# A pending confirmation is abandoned after this long. Chosen to outlast a
# normal "hang on, let me look at the screen" pause without leaving a live
# shutdown button sitting on the HUD for the rest of the day.
TIMEOUT_SECONDS = 90.0


@dataclass(eq=False)
class _Pending:
    key:     str
    title:   str
    detail:  str
    run:     Callable[[], str]
    at:      float            # when it was SHOWN (time.monotonic); 0 while queued
    # Plugins written for Torvis (the same file runs in both) pass these:
    # what to do with the result once it ran, and what to do when it is
    # cancelled, expires or cannot be asked - a caller waiting on the answer
    # (plugins/screen_agent) is released at once.
    report:    Optional[Callable[[str], None]] = None
    on_cancel: Optional[Callable[[], None]] = None
    token:     int = 0        # which banner an answer belongs to


# PAK ABU: a queue, not a single slot. "Message Ali and Siti" makes two gated
# calls in a row; the old single slot silently replaced the first, and its
# on_cancel never ran. Each waits its turn, shown one banner at a time, and
# each gets its own 90 s from the moment it is shown.
_queue: "deque[_Pending]" = deque()
_lock = threading.Lock()
_gen = 0                                   # bumps whenever the head changes
_timer: Optional[threading.Timer] = None
_next_token = 0
_show_takes_token = False

# Set once at startup by main.py. Signature: (title, detail) -> None for show,
# and () -> None for hide. Both are marshalled onto the Qt thread by the UI.
_show_cb: Optional[Callable[[str, str], None]] = None
_hide_cb: Optional[Callable[[], None]] = None
_log_cb:  Optional[Callable[[str], None]] = None


def bind(show, hide, log=None) -> None:
    """Wire this module to the HUD. Called once from main.py at startup."""
    global _show_cb, _hide_cb, _log_cb, _show_takes_token
    _show_cb, _hide_cb, _log_cb = show, hide, log
    # A banner that is handed a token returns it with the answer, so a click
    # meant for a banner that has since gone can never answer the next one.
    _show_takes_token = False
    if show is not None:
        try:
            import inspect
            ps = inspect.signature(show).parameters.values()
            _show_takes_token = (any(p.kind == p.VAR_POSITIONAL for p in ps)
                                 or len([p for p in ps if p.kind in (p.POSITIONAL_ONLY,
                                         p.POSITIONAL_OR_KEYWORD)]) >= 3)
        except (TypeError, ValueError):
            pass


def _log(msg: str) -> None:
    if _log_cb:
        try:
            _log_cb(msg)
        except Exception:
            pass


def _call(fn, *args) -> None:
    if fn is None:
        return
    try:
        fn(*args)
    except Exception as e:
        print(f"[Confirm] callback failed: {type(e).__name__}: {e}")


def _hide() -> None:
    if _hide_cb:
        try:
            _hide_cb()
        except Exception:
            pass


def _stop_timer_locked() -> None:
    global _timer, _gen
    _gen += 1
    if _timer is not None:
        _timer.cancel()
        _timer = None


def _show_head() -> None:
    """Put the head of the queue on screen and start its clock. A head the UI
    refuses to show is cancelled and the next one tried."""
    global _timer
    while True:
        with _lock:
            _stop_timer_locked()
            if not _queue:
                return
            head = _queue[0]
            head.at = time.monotonic()
            gen = _gen
            _timer = threading.Timer(TIMEOUT_SECONDS, _expire, (head, gen))
            _timer.daemon = True
            _timer.start()
        try:
            if _show_cb is None:
                raise RuntimeError("no interface")
            if _show_takes_token:
                _show_cb(head.title, head.detail, head.token)
            else:
                _show_cb(head.title, head.detail)
            return
        except Exception as e:
            print(f"[Confirm] could not show '{head.title}': {e}")
            with _lock:
                if _queue and _queue[0] is head:
                    _queue.popleft()
                    _stop_timer_locked()
            _call(head.on_cancel)


def _after_head_removed() -> None:
    with _lock:
        more = bool(_queue)
    if more:
        _show_head()
    else:
        _hide()


def _expire(item: _Pending, gen: int) -> None:
    with _lock:
        if not _queue or _queue[0] is not item or gen != _gen:
            return
        _queue.popleft()
        _stop_timer_locked()
    _log(f"SYS: Confirmation expired — {item.title}")
    _call(item.on_cancel)
    _after_head_removed()


def request(key: str, title: str, detail: str, run: Callable[[], str],
            report: Optional[Callable[[str], None]] = None,
            on_cancel: Optional[Callable[[], None]] = None,
            always: Optional[Callable[[], None]] = None,
            on_behalf: bool = False) -> str:
    """Park an irreversible action behind the on-screen gate.

    `report(result)` receives what `run` returned once it ran; `on_cancel()`
    is called when it is cancelled, expires or cannot be asked. `always` and
    `on_behalf` are accepted for plugins written for Torvis: here every such
    step is simply asked, as a plain confirmation.

    Returns the sentence the tool should hand back to the model — phrased as an
    instruction so the assistant asks the user out loud in their own language,
    rather than reading an English string verbatim."""
    if _show_cb is None:
        # No interface bound (headless, or a very early call). Refuse rather
        # than silently performing something irreversible.
        _call(on_cancel)
        return (f"I cannot confirm '{title}' right now because the interface is "
                f"not available, so I have not done it.")

    global _next_token
    with _lock:
        _next_token += 1
        item = _Pending(key=key, title=title, detail=detail, run=run, at=0.0,
                        report=report, on_cancel=on_cancel, token=_next_token)
        _queue.append(item)
        first = len(_queue) == 1
        waiting = len(_queue)

    if first:
        _show_head()
        with _lock:
            shown = item in _queue
        if not shown:
            return f"Could not ask for confirmation of '{title}'. Nothing was done."

    _log(f"SYS: Awaiting confirmation — {title}")
    more = (f" ({waiting} waiting) It shows on screen after the ones before it."
            if waiting > 1 else "")
    return (
        f"[CONFIRMATION_PENDING] I have put a confirmation on screen for: {title}.{more} "
        f"Say ONE short sentence in the user's own language telling them you need "
        f"them to confirm it on the HUD before you do it. Do not claim it is done."
    )


def resolve(accepted: bool, token: Optional[int] = None) -> None:
    """Called by the UI when the user presses CONFIRM or CANCEL.

    Runs the stored callable on a worker thread — this is invoked from the Qt
    thread, and shutting the machine down from inside a button handler would
    freeze the interface on its way out. Then the next waiting one is shown."""
    with _lock:
        if token is not None and (not _queue or _queue[0].token != token):
            stale = True
        else:
            stale = False
            p = _queue.popleft() if _queue else None
            _stop_timer_locked()
    if stale:
        # The banner this answer came from is gone; the one now waiting has
        # its own banner on the way and has not been answered.
        _log("SYS: An answer arrived for a confirmation that had already closed — ignored.")
        return

    if p is None:
        _hide()
        return

    if time.monotonic() - p.at > TIMEOUT_SECONDS:
        _log(f"SYS: Confirmation expired — {p.title}")
        _call(p.on_cancel)
    elif not accepted:
        _log(f"SYS: Cancelled — {p.title}")
        _call(p.on_cancel)
    else:
        def _worker():
            try:
                result = p.run() or "Done."
                _log(f"SYS: Confirmed — {p.title}. {result}")
            except Exception as e:
                result = f"It failed: {e}"
                _log(f"ERR: {p.title} failed — {e}")
            _call(p.report, str(result))

        threading.Thread(target=_worker, daemon=True,
                         name=f"confirm-{p.key}").start()

    _after_head_removed()


def _head_live() -> Optional[_Pending]:
    if not _queue:
        return None
    h = _queue[0]
    if h.at and time.monotonic() - h.at > TIMEOUT_SECONDS:
        return None
    return h


def pending_title() -> str:
    """'' when nothing is waiting. Lets an action avoid stacking two banners."""
    with _lock:
        h = _head_live()
        return h.title if h else ""


def pending_count() -> int:
    """How many confirmations are queued, the one on screen included."""
    with _lock:
        return len(_queue)


def withdraw(key: str) -> bool:
    """Take a waiting question of this `key` off the queue without running
    it (its asker stopped). True when there was one."""
    with _lock:
        idx = next((i for i, it in enumerate(_queue) if it.key == key), None)
        if idx is None:
            return False
        del _queue[idx]
        was_head = idx == 0
        if was_head:
            _stop_timer_locked()
    if was_head:
        _after_head_removed()
    return True


def pending_since() -> Optional[float]:
    """When (time.monotonic) the waiting question was put on screen, or None.
    An answer that is not a press - a gesture - must have begun after it."""
    with _lock:
        h = _head_live()
        return h.at if h else None


def _reset_for_tests() -> None:
    with _lock:
        _queue.clear()
        _stop_timer_locked()


def ask_and_wait(key: str, title: str, detail: str,
                 timeout: Optional[float] = None) -> bool:
    """Ask on screen and BLOCK until the user answers. True only on CONFIRM;
    False on cancel, expiry or when there is no interface. For background jobs
    that must pause mid-way (the coding agent before it runs code). Call it
    from a worker thread, never the Qt thread."""
    answered = threading.Event()
    approved = [False]

    def _yes() -> str:
        approved[0] = True
        answered.set()
        return "Approved."

    request(key=key, title=title, detail=detail, run=_yes,
            on_cancel=answered.set)
    if not answered.wait(TIMEOUT_SECONDS + 5 if timeout is None else timeout):
        withdraw(key)
    return approved[0]
