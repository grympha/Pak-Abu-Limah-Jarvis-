"""Every route to a risky tool waits for the on-screen CONFIRM: the action
registry (voice, routines, tasks, phone dashboard) and the plugin registry
(plugins and player.run_tool).

    python tools/test_gate_routes.py
"""
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from core import confirm, policy                                # noqa: E402
from core.action_loader import ActionRecord, ActionRegistry      # noqa: E402
from core.plugin_loader import PluginRecord, PluginRegistry      # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


calls = {"send_message": 0, "open_app": 0}
said = []
spoke = threading.Event()
shown = []


def handler(name):
    def h(parameters=None, player=None):
        calls[name] += 1
        return f"{name} done"
    return h


def say(text):
    said.append(text)
    spoke.set()


def rig():
    for k in calls:
        calls[k] = 0
    said.clear(); shown.clear(); spoke.clear()
    confirm._reset_for_tests()
    confirm.bind(lambda t, d: shown.append(t), lambda: None, None)
    policy.bind_reporter(say)


def actions():
    recs = {n: ActionRecord(name=n, handler=handler(n), valid=True) for n in calls}
    return ActionRegistry(recs, logger=lambda m: None)


def plugins():
    recs = {n: PluginRecord(name=n, run=handler(n), valid=True) for n in calls}
    return PluginRegistry(recs, logger=lambda m: None)


SEND = {"receiver": "Ali", "message_text": "hi", "platform": "WhatsApp"}

for route, make, run in (
    ("action", actions, lambda reg, n, p: reg.run(n, p, {})),
    ("plugin", plugins, lambda reg, n, p: reg.run(n, p, player=None)),
):
    rig()
    reg = make()
    r = run(reg, "send_message", dict(SEND))
    check(f"{route}: gated_action_not_executed_until_confirm",
          "[CONFIRMATION_PENDING]" in r and calls["send_message"] == 0, (r, calls))
    confirm.resolve(True)
    spoke.wait(2)
    check(f"{route}: confirmed_runs_once_without_new_banner",
          calls["send_message"] == 1 and len(shown) == 1, (calls, shown))
    check(f"{route}: result is spoken", said and "send_message done" in said[-1], said)

    rig()
    run(reg, "send_message", dict(SEND))
    confirm.resolve(False)
    spoke.wait(2)
    check(f"{route}: cancel_reports_and_never_runs",
          calls["send_message"] == 0 and said and "Cancelled" in said[-1], (calls, said))

    rig()
    r = run(reg, "open_app", {"app_name": "chrome"})
    check(f"{route}: ungated_runs_immediately",
          calls["open_app"] == 1 and not shown and r == "open_app done", (calls, shown, r))

# headless_refuses
rig()
confirm.bind(None, None, None)
r = actions().run("send_message", dict(SEND), {})
check("headless_refuses", calls["send_message"] == 0 and "not done" in r.lower(), r)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
