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
    ("Autonomous Forex/XAUUSD trading system", "More options for Autonomous Forex/XAUUSD trading system"),
    ("OpenJarvis installation Running", "More options for OpenJarvis installation"),
    ("Check and clean up the C: drive Started by Claude from Check", "More options for Check and clean up the C: drive"),
    ("Fantasy Premier League 26/27 team selection", None),
]
check("claude_titles_cleaned", A._claude_titles(claude_raw) ==
      ["Autonomous Forex/XAUUSD trading system", "OpenJarvis installation",
       "Check and clean up the C: drive", "Fantasy Premier League 26/27 team selection"],
      A._claude_titles(claude_raw))
check("gpt_title_cleaned", A._gpt_title("Pinned chatAnalyze Buy Reason") == "Analyze Buy Reason"
      and A._gpt_title("OpenBot · Risk Architect") == "OpenBot · Risk Architect")

# ── picking a chat by its words ──────────────────────────────────────────────
titles = ["Autonomous Forex/XAUUSD trading system", "Fantasy Premier League 26/27 team selection",
          "XAUUSD Opening Range Breakout backtest", "OpenBot · Risk Architect", "OpenBot · Planner",
          "OpenBot · ChatGPT", "OpenBot · ChatGPT"]
check("pick_by_words", A._pick(titles, "fantasy premier league chat") == (["Fantasy Premier League 26/27 team selection"], 1))
check("pick_exact_wins", A._pick(titles, "openbot planner")[0] == ["OpenBot · Planner"])
check("pick_ambiguous", len(A._pick(titles, "xauusd")[0]) == 2)
check("pick_none", A._pick(titles, "cooking recipes")[0] == [])
check("pick_same_name_twice_is_one_title", A._pick(titles, "openbot chatgpt")[0] == ["OpenBot · ChatGPT"])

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

out = run(app="claude", action="open", chat="fantasy premier league")
check("claude_opens_named_chat", log == [("open", "claude", "Fantasy Premier League 26/27 team selection")], log)
check("claude_open_says_title", "Fantasy Premier League" in out, out)

out = run(app="claude", action="open", chat="fantasy premier league", prompt="Pick my captain")
check("claude_types_never_sends", log[-1] == ("type", "claude", "Pick my captain", False), log)
check("claude_user_presses_send", "send" in out.lower(), out)

out = run(app="chatgpt", action="open", chat="risk architect", prompt="Check today's drawdown")
check("gpt_types_and_sends", log == [("open", "chatgpt", "OpenBot · Risk Architect"),
                                    ("type", "chatgpt", "Check today's drawdown", True)], log)

out = run(app="claude", action="open", chat="xauusd")
check("ambiguous_opens_nothing", log == [], log)
check("ambiguous_names_choices", "Autonomous Forex" in out and "Opening Range" in out, out)

out = run(app="chatgpt", action="open", chat="cooking")
check("not_found_opens_nothing", log == [] and "can't see" in out.lower(), out)

out = run(app="chatgpt", action="open")
check("open_without_name_asks", log == [] and "which chat" in out.lower(), out)

out = run(app="chatgpt", action="list")
check("list_names_chats", "Risk Architect" in out and "Planner" in out and not log, out)

def boom(*a): raise OSError("window gone")
A._chats = boom
out = run(app="claude", action="open", chat="fantasy")
check("never_raises", isinstance(out, str) and "couldn't" in out.lower(), out)
A._chats = lambda app: list(CHATS[app])

out = run(app="claude", prompt="New idea")          # old behaviour unchanged: new chat
check("default_is_new_chat", log and log[0][0] == "url", log)

# ── CONFIRM ──────────────────────────────────────────────────────────────────
G = policy.classify
check("gpt_open_with_prompt_held", G("app_prompt", {"app": "chatgpt", "action": "open", "chat": "risk", "prompt": "go"}) is not None)
check("gpt_open_only_not_held", G("app_prompt", {"app": "chatgpt", "action": "open", "chat": "risk"}) is None)
check("gpt_list_not_held", G("app_prompt", {"app": "chatgpt", "action": "list"}) is None)
check("claude_open_type_not_held", G("app_prompt", {"app": "claude", "action": "open", "chat": "x", "prompt": "go"}) is None)
g = G("app_prompt", {"app": "chatgpt", "action": "open", "chat": "risk architect", "prompt": "go"})
check("gpt_open_banner_names_chat", g is not None and "risk architect" in (g.title + g.detail).lower(), g)

src = (ROOT / "plugins" / "app_prompt.py").read_text(encoding="utf-8")
check("never_clicks_archive_or_delete", all(w not in src for w in ('"Archive', "'Archive", '"Delete', "'Delete")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
