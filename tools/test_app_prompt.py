"""Pak Abu types a prompt into the Claude or ChatGPT desktop app (plugins/app_prompt.py).

  * Claude: a NEW chat opens with the prompt typed in; the user presses send
    (Claude's own warning for typed-in prompts stays in front of them).
  * ChatGPT: a NEW chat, paste, Enter - only after the on-screen CONFIRM, and
    never into a window that is not ChatGPT.

    python tools/test_app_prompt.py

Touches no real window, keyboard or clipboard: every seam is replaced.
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

log = []
state = {"fg": "chatgpt", "clip": "user's clipboard", "running": True, "lose_focus_at": None}

def fake_keys(*keys):
    log.append(("keys",) + keys)
    if state["lose_focus_at"] and keys == state["lose_focus_at"]:
        state["fg"] = "other"

A._open_url = lambda url: log.append(("url", url))
A._find_window = lambda: 101 if state["running"] else None
A._launch = lambda: (log.append(("launch",)), state.__setitem__("running", True))
A._focus = lambda h: (log.append(("focus", h)), state.__setitem__("fg", "chatgpt"))
A._is_front = lambda h: state["fg"] == "chatgpt"
A._keys = fake_keys
A._clip_get = lambda: state["clip"]
A._clip_set = lambda t: (log.append(("clip", t)), state.__setitem__("clip", t))
A._sleep = lambda s: None

def reset(**kw):
    log.clear(); state.update(fg="chatgpt", clip="user's clipboard", running=True, lose_focus_at=None)
    state.update(kw)

# ── Claude: new chat, prompt typed in, not sent ─────────────────────────────
reset()
out = A.run({"app": "claude", "prompt": "Explain FVG & BBMA?"})
urls = [x[1] for x in log if x[0] == "url"]
check("claude_opens_new_chat", urls and urls[0].startswith("claude://claude.ai/new?q="), log)
check("claude_prompt_encoded", urls and "Explain%20FVG%20%26%20BBMA%3F" in urls[0], urls)
check("claude_presses_no_keys", not [x for x in log if x[0] == "keys"], log)
check("claude_user_sends", "send" in out.lower() and "claude" in out.lower(), out)

# ── ChatGPT: focus, new chat, paste, Enter, clipboard put back ──────────────
reset()
out = A.run({"app": "chatgpt", "prompt": "Summarise today's Expense news"})
keys = [x[1:] for x in log if x[0] == "keys"]
check("gpt_new_chat_then_paste_then_enter", keys == [("ctrl", "n"), ("ctrl", "v"), ("enter",)], keys)
check("gpt_pastes_the_prompt", ("clip", "Summarise today's Expense news") in log, log)
check("gpt_clipboard_restored", state["clip"] == "user's clipboard", state["clip"])
check("gpt_says_sent", "sent" in out.lower() and "chatgpt" in out.lower(), out)

# never Enter into another window
reset(lose_focus_at=("ctrl", "v"))
out = A.run({"app": "chatgpt", "prompt": "hello"})
check("focus_lost_no_enter", ("keys", "enter") not in log, log)
check("focus_lost_says_so", "not sent" in out.lower(), out)
check("focus_lost_clipboard_restored", state["clip"] == "user's clipboard", state["clip"])

reset(fg="other")
A._focus = lambda h: log.append(("focus", h))          # the app will not come to the front
out = A.run({"app": "chatgpt", "prompt": "hello"})
check("no_front_no_keys", not [x for x in log if x[0] == "keys"], log)
check("no_front_says_so", "not sent" in out.lower(), out)
A._focus = lambda h: (log.append(("focus", h)), state.__setitem__("fg", "chatgpt"))

# not running: started, then used
reset(running=False)
out = A.run({"app": "chatgpt", "prompt": "hello"})
check("gpt_launched_when_closed", ("launch",) in log and ("keys", "enter") in log, (log, out))

# ── bad input, never raises ─────────────────────────────────────────────────
reset()
check("empty_prompt_asks", "what" in A.run({"app": "chatgpt", "prompt": "  "}).lower() and not log)
check("unknown_app", "chatgpt or grok bot" in A.run({"app": "gemini", "prompt": "hi"}).lower())
check("too_long_refused", "too long" in A.run({"app": "chatgpt", "prompt": "x" * 9000}).lower() and not log)
check("app_names_understood", A._app("ChatGPT app") == "chatgpt" and A._app("Codex") == "chatgpt"
      and A._app("claude app") == "claude")

def boom(*a): raise OSError("no window")
A._find_window = boom
try:
    out = A.run({"app": "chatgpt", "prompt": "hi"})
    check("never_raises", isinstance(out, str) and "not sent" in out.lower(), out)
except Exception as e:
    check("never_raises", False, e)
A._open_url = boom
try:
    check("never_raises_claude", isinstance(A.run({"app": "claude", "prompt": "hi"}), str))
except Exception as e:
    check("never_raises_claude", False, e)

# ── CONFIRM: ChatGPT send is held; Claude (not sent) is not ─────────────────
g = policy.classify("app_prompt", {"app": "chatgpt", "prompt": "Summarise the news"})
check("gpt_held_for_confirm", g is not None and "ChatGPT" in g.title and "Summarise the news" in g.detail, g)
check("claude_not_held", policy.classify("app_prompt", {"app": "claude", "prompt": "hi"}) is None)

# ── shape and rules ──────────────────────────────────────────────────────────
check("plugin_shape", A.PLUGIN["name"] == "app_prompt" and callable(A.run)
      and "prompt" in A.PLUGIN["parameters"]["properties"])
src = (ROOT / "plugins" / "app_prompt.py").read_text(encoding="utf-8")
check("no_qt", "PyQt" not in src)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
