"""Pak Abu opens a chat the user names in the Claude or ChatGPT app, and can type
a prompt into it (plugins/app_prompt.py, actions 'open' and 'list').

  * Only chats in the app's sidebar; the chat is picked by its words.
  * Two or more matches -> ask, open nothing. None -> say so.
  * Claude: the prompt is typed in, never sent. ChatGPT: sent after CONFIRM.

    python tools/test_app_chats.py

No real window, keyboard or clipboard: the seams are replaced.
"""
import os, sys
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
from core import policy

# ── cleaning the names the apps show ─────────────────────────────────────────
claude_raw = [  # (link name, "More options for ..." name) as the Claude app reports them
    ("Home budget/Expense tracker sheet", "More options for Home budget/Expense tracker sheet"),
    ("Printer driver installation Running", "More options for Printer driver installation"),
    ("Check and clean up the C: drive Started by Claude from Check", "More options for Check and clean up the C: drive"),
    ("Garden Plan Spring 2027 seed selection", None),
]
check("claude_titles_cleaned", A._claude_titles(claude_raw) ==
      ["Home budget/Expense tracker sheet", "Printer driver installation",
       "Check and clean up the C: drive", "Garden Plan Spring 2027 seed selection"],
      A._claude_titles(claude_raw))
check("gpt_title_cleaned", A._gpt_title("Pinned chatCompare Phone Plans") == "Compare Phone Plans"
      and A._gpt_title("Helper · Story Writer") == "Helper · Story Writer")

# ── picking a chat by its words ──────────────────────────────────────────────
titles = ["Home budget/Expense tracker sheet", "Garden Plan Spring 2027 seed selection",
          "Expense Receipts Sorting test", "Helper · Story Writer", "Helper · Planner",
          "Helper · ChatGPT", "Helper · ChatGPT"]
check("pick_by_words", A._pick(titles, "garden plan spring chat") == (["Garden Plan Spring 2027 seed selection"], 1))
check("pick_exact_wins", A._pick(titles, "helper planner")[0] == ["Helper · Planner"])
check("pick_ambiguous", len(A._pick(titles, "expense")[0]) == 2)
check("pick_none", A._pick(titles, "cooking recipes")[0] == [])
check("pick_same_name_twice_is_one_title", A._pick(titles, "helper chatgpt")[0] == ["Helper · ChatGPT"])

# ── run(): seams replaced ────────────────────────────────────────────────────
log = []
CHATS = {"claude": titles[:3], "chatgpt": titles[3:]}
A._chats = lambda app: list(CHATS[app])
A._open_chat = lambda app, title: log.append(("open", app, title))
A._type_in = lambda app, text, send: log.append(("type", app, text, send))
A._open_url = lambda url: log.append(("url", url))

def run(**p):
    log.clear()
    return A.run(p)

out = run(app="claude", action="open", chat="garden plan spring")
check("claude_opens_named_chat", log == [("open", "claude", "Garden Plan Spring 2027 seed selection")], log)
check("claude_open_says_title", "Garden Plan Spring" in out, out)

out = run(app="claude", action="open", chat="garden plan spring", prompt="Pick the best one")
check("claude_types_never_sends", log[-1] == ("type", "claude", "Pick the best one", False), log)
check("claude_user_presses_send", "send" in out.lower(), out)

out = run(app="chatgpt", action="open", chat="story writer", prompt="Check today's drawdown")
check("gpt_types_and_sends", log == [("open", "chatgpt", "Helper · Story Writer"),
                                    ("type", "chatgpt", "Check today's drawdown", True)], log)

out = run(app="claude", action="open", chat="expense")
check("ambiguous_opens_nothing", log == [], log)
check("ambiguous_names_choices", "Home budget" in out and "Receipts Sorting" in out, out)

out = run(app="chatgpt", action="open", chat="cooking")
check("not_found_opens_nothing", log == [] and "can't see" in out.lower(), out)

out = run(app="chatgpt", action="open")
check("open_without_name_asks", log == [] and "which chat" in out.lower(), out)

out = run(app="chatgpt", action="list")
check("list_names_chats", "Story Writer" in out and "Planner" in out and not log, out)

def boom(*a): raise OSError("window gone")
A._chats = boom
out = run(app="claude", action="open", chat="fantasy")
check("never_raises", isinstance(out, str) and "couldn't" in out.lower(), out)
A._chats = lambda app: list(CHATS[app])

out = run(app="claude", prompt="New idea")          # old behaviour unchanged: new chat
check("default_is_new_chat", log and log[0][0] == "url", log)

# ── CONFIRM ──────────────────────────────────────────────────────────────────
G = policy.classify
check("gpt_open_with_prompt_held", G("app_prompt", {"app": "chatgpt", "action": "open", "chat": "story", "prompt": "go"}) is not None)
check("gpt_open_only_not_held", G("app_prompt", {"app": "chatgpt", "action": "open", "chat": "story"}) is None)
check("gpt_list_not_held", G("app_prompt", {"app": "chatgpt", "action": "list"}) is None)
check("claude_open_type_not_held", G("app_prompt", {"app": "claude", "action": "open", "chat": "x", "prompt": "go"}) is None)
g = G("app_prompt", {"app": "chatgpt", "action": "open", "chat": "story writer", "prompt": "go"})
check("gpt_open_banner_names_chat", g is not None and "story writer" in (g.title + g.detail).lower(), g)

src = (ROOT / "plugins" / "app_prompt.py").read_text(encoding="utf-8")
check("never_clicks_archive_or_delete", all(w not in src for w in ('"Archive', "'Archive", '"Delete', "'Delete")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
