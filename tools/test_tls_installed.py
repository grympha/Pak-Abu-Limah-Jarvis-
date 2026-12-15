"""Starting the app makes every plain urllib call trust certifi's roots too
(core/tls.install), so MET Norway's weather (HARICA root) works on a Windows
whose own store lacks that root.

    python tools/test_tls_installed.py
"""
import os, sys, ssl, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

def installed_handler_ctx():
    op = urllib.request._opener
    if op is None:
        return None
    for h in op.handlers:
        if isinstance(h, urllib.request.HTTPSHandler):
            return getattr(h, "_context", None)
    return None

check("not_installed_before", installed_handler_ctx() is None)
import main  # noqa: F401  (import only; the app starts under __main__)
from core import tls
ctx = installed_handler_ctx()
check("main_installs_shared_context", ctx is tls.context(), ctx)
check("still_checks_certificates", ctx is not None and ctx.verify_mode == ssl.CERT_REQUIRED
      and ctx.check_hostname)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
