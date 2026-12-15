"""The coding agent asks on screen before it installs packages or runs code it
wrote (confirm.ask_and_wait), and does nothing when the answer is no.

    python tools/test_dev_agent_gate.py
"""
import os
import sys
import tempfile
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

from core import confirm                      # noqa: E402
from actions import dev_agent as D            # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


shown = []


def bind():
    shown.clear()
    confirm._reset_for_tests()
    confirm.bind(lambda t, d: shown.append((t, d)), lambda: None, None)


def answer_when_shown(accepted):
    def go():
        for _ in range(200):
            if shown:
                confirm.resolve(accepted)
                return
            time.sleep(0.01)
    threading.Thread(target=go, daemon=True).start()


# ask_and_wait
bind(); answer_when_shown(True)
check("ask_and_wait_true_on_confirm", confirm.ask_and_wait("k", "Run x", "python x.py") is True)
bind(); answer_when_shown(False)
check("ask_and_wait_false_on_cancel", confirm.ask_and_wait("k", "Run x", "python x.py") is False)
confirm._reset_for_tests(); confirm.bind(None, None, None)
check("ask_and_wait_false_headless", confirm.ask_and_wait("k", "Run x", "") is False)
bind()
old = confirm.TIMEOUT_SECONDS
confirm.TIMEOUT_SECONDS = 0.2
try:
    check("ask_and_wait_false_on_timeout", confirm.ask_and_wait("k", "Run x", "", timeout=2) is False)
finally:
    confirm.TIMEOUT_SECONDS = old

# dev_agent paths, with subprocess recorded
real_run, real_ask = D.subprocess.run, confirm.ask_and_wait
ran = []


class Done:
    returncode = 1
    stdout = ""
    stderr = ""


def fake_run(args, **kw):
    ran.append(list(args))
    return Done()


tmp = Path(tempfile.mkdtemp())
D.subprocess.run = fake_run
try:
    confirm.ask_and_wait = lambda *a, **k: False
    ran.clear()
    r = D._install_dependencies(["requests"], tmp)
    installs = [a for a in ran if "install" in a]
    check("install_skipped_when_declined", not installs and "not installed" in r.lower(), (ran, r))
    check("install: pip show still checked", any("show" in a for a in ran), ran)

    ran.clear()
    r = D._run_project("python main.py", tmp)
    check("run_skipped_when_declined", not ran and "did not run" in r.lower(), (ran, r))
    check("run: declined marker", D._declined(r), r)

    ran.clear()
    ok = D._try_auto_install("ModuleNotFoundError: No module named 'flask'", tmp)
    check("auto_install_skipped_when_declined", ok is False and not ran, ran)

    asked = []
    confirm.ask_and_wait = lambda key, title, detail, **k: asked.append((title, detail)) or True
    ran.clear()
    D._run_project("python main.py", tmp)
    check("run_asks_with_command_then_runs",
          asked and "main.py" in asked[-1][1] and len(ran) == 1, (asked, ran))
finally:
    D.subprocess.run, confirm.ask_and_wait = real_run, real_ask

# improve mode: without approval it never runs the project's tests or imports
# the changed files - static checks only.
import core.code_checks as CC
real_cc = (CC.runtime_problems, CC.run_tests, CC.static_problems)
ran_code = []
CC.runtime_problems = lambda *a, **k: ran_code.append("import") or {}
CC.run_tests = lambda *a, **k: ran_code.append("tests") or {"ok": True, "failed": []}
CC.static_problems = lambda *a, **k: {}
try:
    left = D._test_and_fix(tmp, {"a.py": "x = 1\n"}, [], {}, "", "", None,
                           stack={"test_cmd": "pytest", "test_name": "pytest"},
                           may_run=False)
    check("improve_runs_no_code_when_declined", ran_code == [] and left == {}, ran_code)
    ran_code.clear()
    D._test_and_fix(tmp, {"a.py": "x = 1\n"}, [], {}, "", "", None,
                    stack={"test_cmd": "pytest", "test_name": "pytest"}, may_run=True)
    check("improve_runs_code_when_approved", "import" in ran_code and "tests" in ran_code, ran_code)
finally:
    CC.runtime_problems, CC.run_tests, CC.static_problems = real_cc

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
