"""Folder hologram voice plugin (plugins/folder_holo.py). Fake player; no window.

    python tools/test_folder_holo_plugin.py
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

from core import folder_view as FV
tmp = Path(tempfile.mkdtemp()).resolve()
(tmp / "Downloads").mkdir()
FV._roots_override = [tmp]

from plugins import folder_holo as P

class Player:
    def __init__(self, is_open=False):
        self.calls, self.open = [], is_open
    def show_folder(self, path): self.calls.append(("show", path))
    def folder_command(self, cmd, arg=""): self.calls.append((cmd, arg))
    def hide_folder(self): self.calls.append(("hide",))
    def folder_is_open(self): return self.open
    def write_log(self, t): pass

check("plugin_shape", P.PLUGIN["name"] == "folder_holo"
      and P.PLUGIN["parameters"]["properties"]["action"]["enum"]
      == ["open", "next", "previous", "pick", "back", "open_app", "close"])
d = P.PLUGIN["description"].lower()
check("description", "hologram" in d and "never" in d and "pick" in d, d)

pl = Player()
out = P.run({"action": "open", "folder": "downloads"}, pl)
check("open_downloads", pl.calls == [("show", str(tmp / "Downloads"))], (pl.calls, out))
check("open_reply", "downloads" in out.lower(), out)

pl = Player()
out = P.run({"action": "open", "folder": "C:\\Windows"}, pl)
check("refuse_windows", not pl.calls and "only" in out.lower() and "your own" in out.lower(), out)
pl = Player()
out = P.run({"action": "open"}, pl)
check("open_asks_which", not pl.calls and "which" in out.lower(), out)

pl = Player(False)
out = P.run({"action": "pick", "number": 3}, pl)
check("pick_needs_open", not pl.calls and "open a folder first" in out.lower(), out)
pl = Player(True)
P.run({"action": "pick", "number": 3}, pl)
check("pick_command", pl.calls == [("pick", "3")], pl.calls)
pl = Player(True)
out = P.run({"action": "pick"}, pl)
check("pick_needs_number", not pl.calls and "number" in out.lower(), out)

for act in ("next", "previous", "back", "open_app"):
    pl = Player(True)
    P.run({"action": act}, pl)
    check(f"maps_{act}", pl.calls == [(act, "")], pl.calls)
pl = Player(True)
P.run({"action": "close"}, pl)
check("maps_close", pl.calls == [("hide",)], pl.calls)

try:
    out = P.run({"action": "open", "folder": "downloads"}, None)
    check("no_player", isinstance(out, str) and out, out)
except Exception as e:
    check("no_player", False, e)

class Bad(Player):
    def show_folder(self, path): raise RuntimeError("boom")
try:
    out = P.run({"action": "open", "folder": "downloads"}, Bad())
    check("player_raises", isinstance(out, str) and "boom" in out, out)
except Exception as e:
    check("player_raises", False, e)
try:
    out = P.run({"action": "dance"}, Player(True))
    check("unknown_action", isinstance(out, str), out)
except Exception as e:
    check("unknown_action", False, e)

_r = P.folder_view.resolve
P.folder_view.resolve = lambda s: Path("D:\\")
pl = Player()
out = P.run({"action": "open", "folder": "D drive"}, pl)
P.folder_view.resolve = _r
check("drive_reply_names_drive", "D:" in out and "your  " not in out, out)

src = (ROOT / "plugins" / "folder_holo.py").read_text(encoding="utf-8")
check("no_qt", "PyQt6" not in src)
check("no_file_changes", not any(w in src for w in ("remove(", "unlink(", "rename(", "rmtree", "shutil", "startfile")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
