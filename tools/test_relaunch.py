"""Restart from the tray: a helper waits for this process to end, then starts
Pak Abu again the same way (core/relaunch.py). Uses tiny stand-in scripts;
never starts the real app.

    python tools/test_relaunch.py
"""
import os, sys, time, tempfile, subprocess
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

from core import relaunch as R

tmp = Path(tempfile.mkdtemp())
marker = tmp / "started.txt"
target = tmp / "fake_main.py"
target.write_text("import sys, pathlib\npathlib.Path(sys.argv[1]).write_text('again ' + ' '.join(sys.argv[2:]))\n",
                  encoding="utf-8")

# a stand-in "old Pak Abu" that lives for 1.5 s
old = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
t0 = time.monotonic()
ok = R.relaunch_after_exit(old.pid, [str(target), str(marker), "--x"], cwd=str(tmp),
                           python=sys.executable, log_path=str(tmp / "restart.log"), console=False)
check("helper_started", ok is True, ok)
end = time.monotonic() + 15
while time.monotonic() < end and not marker.exists():
    time.sleep(0.1)
check("started_again", marker.exists() and marker.read_text() == "again --x",
      marker.read_text() if marker.exists() else (tmp / "restart.log").read_text(errors="replace") if (tmp / "restart.log").exists() else "no log")
check("waited_for_old_to_exit", time.monotonic() - t0 >= 1.4 and old.poll() is not None)
check("log_written", (tmp / "restart.log").exists())

# the helper cannot be started -> False, nothing raised
def boom(*a, **k): raise OSError("no python")
R.subprocess.Popen, real = boom, R.subprocess.Popen
try:
    check("spawn_failure_false", R.relaunch_after_exit(os.getpid(), ["main.py"], cwd=str(tmp),
                                                         python="nope.exe", log_path=str(tmp / "x.log")) is False)
except Exception as e:
    check("spawn_failure_false", False, e)
R.subprocess.Popen = real

# the command that would restart this very process
cmd = R.current_command()
check("current_command", cmd[0] == sys.executable and cmd[1:] == sys.argv, cmd)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
