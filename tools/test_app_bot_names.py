"""Pak Abu knows the user's Grok Bot bot names, so "message Mira" goes to Grok Bot
and not to WhatsApp (plugins/app_prompt.py).

  * Each time Grok Bot's sidebar is read, the bot names are saved
    (memory/app_bots.json, private, kept out of git).
  * The plugin's description names them at start-up, marked as Grok Bot bots,
    not WhatsApp / Telegram contacts.

    python tools/test_app_bot_names.py
"""
import json, os, sys, tempfile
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

from plugins import app_prompt as A

tmp = Path(tempfile.mkdtemp()) / "app_bots.json"
A.BOTS_FILE = tmp

check("no_file_plain_description", "Mira" not in A._describe() and A._saved_bots() == [])

bots = ["Mira Chief Of Staff", "Kassim - Football Manager", "Robo - Web Assistant"]
A._entries = lambda app: [(b, object()) for b in bots]
check("reading_grok_list", A._chats("grok") == bots)
check("names_saved", json.loads(tmp.read_text(encoding="utf-8")).get("grok") == bots,
      tmp.read_text(encoding="utf-8") if tmp.exists() else "missing")
d = A._describe()
check("description_names_bots", all(b in d for b in bots), d)
check("description_says_not_whatsapp", "not whatsapp" in d.lower() and "app='grok'" in d, d)

A._entries = lambda app: []                      # an empty read must not wipe the names
A._chats("grok")
check("empty_read_keeps_names", A._saved_bots() == bots, A._saved_bots())

A._entries = lambda app: [("Some chat", object())]
A._chats("chatgpt")
check("other_apps_not_saved", A._saved_bots() == bots and "chatgpt" not in json.loads(tmp.read_text(encoding="utf-8")))

tmp.write_text("{not json", encoding="utf-8")
try:
    check("bad_file_never_raises", A._saved_bots() == [] and isinstance(A._describe(), str))
except Exception as e:
    check("bad_file_never_raises", False, e)

check("description_at_load_is_a_string", isinstance(A.PLUGIN["description"], str) and A.PLUGIN["description"])
check("file_kept_out_of_git", "memory/app_bots.json" in (ROOT / ".gitignore").read_text(encoding="utf-8"))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
