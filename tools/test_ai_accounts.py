"""Setup -> AI ACCOUNTS: connect Claude and ChatGPT (gui/ai_accounts.py).

    python tools/test_ai_accounts.py
"""
import os, sys, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

def pump(sec=1.0):
    end = time.time() + sec
    while time.time() < end:
        app.processEvents(); time.sleep(0.02)

try:
    from gui.ai_accounts import AiAccountsOverlay, SERVICES
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

check("claude_and_chatgpt", [s for s, *_ in SERVICES] == ["claude", "chatgpt"])

# fakes: nothing real is installed, opened or signed in by this test
states = {"claude": "out", "chatgpt": "missing"}
threads, opened, consoles, signed = [], [], [], []
def fake_check(service):
    threads.append(threading.current_thread() is not threading.main_thread())
    time.sleep(0.1)
    return states[service]

ov = AiAccountsOverlay(check=fake_check, open_url=opened.append,
                       run_console=consoles.append, sign_in=signed.append,
                       has_npm=lambda: True)
check("starts_checking", "CHECKING" in ov.status_text("claude").upper())
pump(1.5)
check("checked_off_main_thread", threads and all(threads), threads)
check("claude_signed_out", ov.button_text("claude") == "SIGN IN", ov.button_text("claude"))
check("chatgpt_missing", ov.button_text("chatgpt") == "INSTALL", ov.button_text("chatgpt"))

# 1. sign in goes through the app's own login
ov.click("claude"); pump(0.5)
check("sign_in_uses_app_login", signed == ["claude"], signed)

# 2. ChatGPT install: Node.js present -> the official npm command in a visible window
ov.click("chatgpt"); pump(0.3)
check("chatgpt_install_npm", consoles and "npm install -g @openai/codex" in consoles[-1], consoles)

# 3. without Node.js -> the official page, nothing run
ov2 = AiAccountsOverlay(check=lambda s: "missing", open_url=opened.append,
                        run_console=consoles.append, sign_in=signed.append,
                        has_npm=lambda: False)
pump(0.8); n = len(consoles)
ov2.click("chatgpt"); ov2.click("claude"); pump(0.3)
check("no_npm_opens_page", len(consoles) == n and any("codex" in u for u in opened), opened)
check("claude_install_page", any("claude.com/download" in u for u in opened), opened)

# 4. signed in: done, nothing to click
states.update(claude="in", chatgpt="in")
ov.refresh(); pump(1.5)
check("signed_in_shows_done", ov.button_text("claude").startswith("SIGNED IN")
      and not ov.button_enabled("claude"), (ov.button_text("claude"), ov.button_enabled("claude")))

# 5. a failing check never crashes the panel
def boom(s): raise RuntimeError("no")
ov3 = AiAccountsOverlay(check=boom, open_url=opened.append, run_console=consoles.append,
                        sign_in=signed.append, has_npm=lambda: True)
pump(0.8)
check("check_error_is_shown", "unknown" in ov3.status_text("claude").lower()
      or "couldn't" in ov3.status_text("claude").lower(), ov3.status_text("claude"))

# 6. reachable from Setup
src = (ROOT / "gui/window.py").read_text(encoding="utf-8")
check("setup_has_button", "AI ACCOUNTS" in src and "_open_ai_accounts" in src)
check("is_a_popup", '"AiAccountsOverlay"' in src)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
