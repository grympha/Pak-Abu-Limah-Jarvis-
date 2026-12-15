"""core/confirm.py holds several confirmations in a queue, one banner at a time.

    python tools/test_confirm_queue.py
"""
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from core import confirm  # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


class Rig:
    """Fake HUD plus a record of what ran, was reported or cancelled."""
    def __init__(self):
        self.shown, self.hidden = [], 0
        self.ran, self.reported, self.cancelled = [], [], []
        self.done = threading.Event()
        confirm._reset_for_tests()
        confirm.bind(lambda t, d: self.shown.append(t), self._hide, None)

    def _hide(self):
        self.hidden += 1

    def ask(self, key):
        def run():
            self.ran.append(key)
            return f"{key} ok"

        def report(r):
            self.reported.append(r)
            self.done.set()
        return confirm.request(key=key, title=f"T-{key}", detail="", run=run,
                               report=report,
                               on_cancel=lambda: self.cancelled.append(key))

    def wait(self):
        self.done.wait(2)
        self.done.clear()


def unbind():
    confirm._reset_for_tests()
    confirm.bind(None, None, None)


# single_confirm_runs
r = Rig()
msg = r.ask("a")
check("single: says pending", "[CONFIRMATION_PENDING]" in msg, msg)
confirm.resolve(True)
r.wait()
check("single_confirm_runs", r.ran == ["a"] and r.reported == ["a ok"], (r.ran, r.reported))

# queue_keeps_both
r = Rig()
r.ask("a")
m2 = r.ask("b")
check("queue: one banner at a time", r.shown == ["T-a"], r.shown)
check("queue: second says it waits", "(2 waiting)" in m2, m2)
check("queue: pending_count 2", confirm.pending_count() == 2, confirm.pending_count())
confirm.resolve(False)
check("queue_keeps_both: first cancelled", r.cancelled == ["a"], r.cancelled)
check("queue_keeps_both: second shown next", r.shown == ["T-a", "T-b"], r.shown)
check("queue: title follows head", confirm.pending_title() == "T-b", confirm.pending_title())
confirm.resolve(True)
r.wait()
check("queue_keeps_both: second ran", r.ran == ["b"], r.ran)
check("queue: empty after", confirm.pending_count() == 0 and confirm.pending_title() == "")

# timeout_counts_from_shown: the second item waited 100 s behind the first,
# but its 90 s start when it is shown.
r = Rig()
clock = [1000.0]
real = confirm.time.monotonic
confirm.time.monotonic = lambda: clock[0]
try:
    r.ask("a")
    r.ask("b")
    clock[0] += 80
    confirm.resolve(False)          # a cancelled at 80 s, b shown now
    clock[0] += 60                  # b has waited 140 s in all, 60 s on screen
    check("timeout_counts_from_shown: still pending", confirm.pending_title() == "T-b")
    confirm.resolve(True)
finally:
    confirm.time.monotonic = real
r.wait()
check("timeout_counts_from_shown: ran", r.ran == ["b"], r.ran)

# expired_head_moves_on: nobody answers; after the timeout the next one shows.
r = Rig()
old = confirm.TIMEOUT_SECONDS
confirm.TIMEOUT_SECONDS = 0.2
try:
    r.ask("a")
    r.ask("b")
    time.sleep(0.5)
    check("expired_head_moves_on: a cancelled", r.cancelled[:1] == ["a"], r.cancelled)
    check("expired_head_moves_on: b shown", "T-b" in r.shown, r.shown)
finally:
    confirm.TIMEOUT_SECONDS = old
confirm._reset_for_tests()

# withdraw_middle_item
r = Rig()
r.ask("a"); r.ask("b"); r.ask("c")
check("withdraw_middle_item: true", confirm.withdraw("b") is True)
check("withdraw_middle_item: count", confirm.pending_count() == 2, confirm.pending_count())
check("withdraw: banner untouched", r.shown == ["T-a"], r.shown)
confirm.resolve(False)
check("withdraw: c follows a", r.shown[-1] == "T-c", r.shown)
check("withdraw: b never cancelled-reported twice", "b" not in r.ran)
confirm.resolve(False)

# withdraw_head shows the next
r = Rig()
r.ask("a"); r.ask("b")
confirm.withdraw("a")
check("withdraw_head: next shown", r.shown == ["T-a", "T-b"], r.shown)
confirm.resolve(False)

# headless_still_refuses
unbind()
ran, cancelled = [], []
m = confirm.request(key="x", title="X", detail="", run=lambda: ran.append(1) or "",
                    on_cancel=lambda: cancelled.append(1))
check("headless_still_refuses", not ran and cancelled == [1] and "not done" in m.lower(), m)

# stale_click_ignored: the user's click was on A's banner, but A expired and B
# became head before the click arrived. B must not run on A's click.
tokens = []
ran_b = []
confirm._reset_for_tests()
confirm.bind(lambda t, d, token: tokens.append((t, token)), lambda: None, None)
confirm.request(key="a", title="A", detail="", run=lambda: "a")
confirm.request(key="b", title="B", detail="", run=lambda: ran_b.append(1) or "b")
a_token = tokens[0][1]
confirm.withdraw("a")                 # A leaves; B is shown with its own token
check("stale_click: B shown with a new token", len(tokens) == 2 and tokens[1][1] != a_token, tokens)
confirm.resolve(True, token=a_token)  # the late click on A's banner
time.sleep(0.2)
check("stale_click_ignored", not ran_b and confirm.pending_title() == "B", (ran_b, confirm.pending_title()))
confirm.resolve(True, token=tokens[1][1])
time.sleep(0.2)
check("matching_token_runs", ran_b == [1], ran_b)
confirm._reset_for_tests()

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
