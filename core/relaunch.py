"""core/relaunch.py - PAK ABU: restart the app (the tray's Restart).

A running copy cannot simply start a new one: the phone dashboard's port, the
microphone and the camera are still held until it has gone. So a small helper
process is started first; it waits for this process to end, then starts Pak
Abu again with the same Python, script and arguments, in the same folder.

    relaunch_after_exit(pid, argv, cwd=..., python=..., log_path=..., console=...)
        -> True once the helper is running, False if it could not be started.

The new copy gets a console of its own when this one had one (so its output
can still be read), otherwise its output goes to `log_path`. Whatever the
helper itself hits is written to `log_path` too. No Qt.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parents[1] / "logs" / "restart.log"
WAIT_SECONDS = 60          # the old copy gets this long to close before the helper gives up

_HELPER = r"""
import os, subprocess, sys, time, traceback
pid, cwd, log, console, wait = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4] == "1", float(sys.argv[5])
cmd = sys.argv[6:]
def note(text):
    with open(log, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
try:
    try:
        import psutil
        try:
            psutil.Process(pid).wait(timeout=wait)
        except psutil.NoSuchProcess:
            pass
    except psutil.TimeoutExpired:
        note(f"Pak Abu (pid {pid}) did not close within {wait:.0f} s; not restarting.")
        sys.exit(1)
    time.sleep(0.5)
    if console and os.name == "nt":
        subprocess.Popen(cmd, cwd=cwd, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        out = open(log, "a", encoding="utf-8")
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, **kw)
    note("Restarted: " + " ".join(cmd))
except Exception:
    note("Restart failed:\n" + traceback.format_exc())
"""


def current_command() -> list:
    """The command that started this process: python + script + arguments."""
    return [sys.executable] + list(sys.argv)


def _has_console() -> bool:
    try:
        return bool(sys.stdout) and sys.stdout.isatty()
    except Exception:
        return False


def relaunch_after_exit(pid: int, argv: list, *, cwd: str | None = None, python: str | None = None,
                        log_path: str | None = None, console: bool | None = None) -> bool:
    try:
        python = python or sys.executable
        cwd = cwd or os.getcwd()
        log = Path(log_path) if log_path else LOG_PATH
        log.parent.mkdir(parents=True, exist_ok=True)
        if console is None:
            console = _has_console()
        args = [python, "-c", _HELPER, str(int(pid)), str(cwd), str(log), "1" if console else "0",
                str(WAIT_SECONDS), python] + [str(a) for a in argv]
        helper_out = open(log, "a", encoding="utf-8")
        kw = ({"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP}
              if os.name == "nt" else {"start_new_session": True})
        subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=helper_out,
                         stderr=subprocess.STDOUT, close_fds=True, **kw)
        return True
    except Exception as e:
        print(f"[Restart] could not start the helper: {e}")
        return False
