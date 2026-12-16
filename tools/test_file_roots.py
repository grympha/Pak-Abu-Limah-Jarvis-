"""File tool: extra allowed drives from settings (file_roots), and find
matches folders too, shallow ones first. Temp folders only.

    python tools/test_file_roots.py
"""
import os, sys, tempfile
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

from memory import config_manager as CM
import actions.file_controller as F

tmp = Path(tempfile.mkdtemp())
drive = tmp / "D"
(drive / "Grympha Trading Desk").mkdir(parents=True)
(drive / "Grympha Trading Desk" / "notes.txt").write_text("x")
deep = drive
for i in range(30):                      # a big tree before it, deep first
    deep = deep / f"aaa{i}"
for i in range(700):
    (drive / "aaa0" / f"d{i}").mkdir(parents=True, exist_ok=True)
(drive / "$RECYCLE.BIN").mkdir()
(drive / "$RECYCLE.BIN" / "Grympha Trading Desk old").mkdir()

home = tmp / "home"; home.mkdir()
F._SAFE_ROOTS[:] = [home]                 # the temp folder itself is under the real home
cfg = {}
CM.load_api_keys = lambda: dict(cfg)
check("setting_default_empty", CM.get_file_roots() == [], CM.get_file_roots())

r = F.find_files(name="Grympha Trading Desk", path=str(drive))
check("outside_roots_denied", r.startswith("Access denied"), r)

cfg["file_roots"] = [str(drive)]
check("setting_read", CM.get_file_roots() == [str(drive)])
r = F.find_files(name="Grympha Trading Desk", path=str(drive))
check("finds_folder", "Grympha Trading Desk" in r and "📁" in r, r)
check("skips_recycle_bin", "old" not in r, r)
r = F.find_files(name="notes", path=str(drive))
check("still_finds_files", "notes.txt" in r, r)
check("home_still_allowed", F._is_safe_path(home / "x"))
check("system_still_denied", not F._is_safe_path(Path(os.environ.get("WINDIR", "C:/Windows"))))

cfg["file_roots"] = ["Z:/does/not/exist", 5, None]
check("bad_roots_ignored", F._is_safe_path(home) and not F._is_safe_path(drive))

# no place named: Desktop has nothing, so the saved roots are searched too
cfg["file_roots"] = [str(drive)]
desk = home / "Desktop"; desk.mkdir()
F._get_desktop = lambda: desk
r = F.file_controller({"action": "find", "name": "grympha trading"})
check("unnamed_place_reaches_roots", "📁 Grympha Trading Desk" in r and str(drive) in r, r)
(desk / "grympha trading notes.txt").write_text("x")
r = F.file_controller({"action": "find", "name": "grympha trading"})
check("desktop_hit_first", "grympha trading notes.txt" in r, r)
r = F.file_controller({"action": "find", "name": "grympha trading", "path": "desktop"})
check("named_place_only_there", "notes.txt" in r and str(drive) not in r, r)
r = F.file_controller({"action": "find", "name": "nothing-like-this-xyz"})
check("none_anywhere_says_where", "not found" in r.lower() or "no " in r.lower(), r)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
