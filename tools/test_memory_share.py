"""Share Limah's memory with Claude/ChatGPT (opt-in) and paste ChatGPT's memory in.

    python tools/test_memory_share.py
Uses a temp memory file and a fake setting: the user's own files are untouched.
"""
import os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

import memory.memory_manager as mm
tmp = Path(tempfile.mkdtemp()) / "long_term.json"
mm.MEMORY_PATH = tmp
try:
    import memory.config_manager as cm
    from plugins import ask_ai
    from gui import ai_accounts
except Exception as e:
    check("imports", False, e); print(f"\n{fails} FAILED"); os._exit(1)

# ── 1. paste ChatGPT's memory in ─────────────────────────────────────────────
pasted = """Here's what I remember about you:
- Name: Ali
- Lives in Shah Alam, Selangor
* Trades XAUUSD on MT5 with a BBMA strategy
• Prefers short answers in Bahasa Melayu

1. Has two kids
- My password is hunter2
- API key sk-abc123
- Lives in Shah Alam, Selangor
"""
try:
    n = mm.import_memory_text(pasted)
except Exception as e:
    n = e
mem = mm.load_memory()
vals = [str(mm._entry_value(v)) for c in ("identity", "notes", "preferences") for v in (mem.get(c) or {}).values()]
check("import_counts_facts", n == 5, n)
check("name_goes_to_identity", mm._entry_value((mem.get("identity") or {}).get("name")) == "Ali", mem.get("identity"))
check("bullets_stripped", any(v == "Trades XAUUSD on MT5 with a BBMA strategy" for v in vals), vals)
check("numbered_kept", any("two kids" in v for v in vals), vals)
check("header_line_skipped", not any("what I remember" in v for v in vals), vals)
check("secrets_skipped", not any("hunter2" in v or "sk-abc" in v for v in vals), vals)
check("duplicates_skipped", sum("Shah Alam" in v for v in vals) == 1, vals)
check("import_again_adds_nothing", mm.import_memory_text(pasted) == 0)

# ── 2. the note sent to the AI ───────────────────────────────────────────────
mm.remember("door_pin", "PIN is 4455", "notes")
about = mm.about_user_for_ai()
check("about_has_facts", "Ali" in about and "Shah Alam" in about and "BBMA" in about, about)
check("about_skips_secrets", "4455" not in about, about)
check("about_is_bounded", len(mm.about_user_for_ai(max_chars=120)) <= 120)

# ── 3. ask_ai sends it only when switched on ─────────────────────────────────
sent = []
ask_ai._ask = lambda service, q: sent.append(q) or "fine"
ask_ai._which = lambda exe: "x"
cm.get_share_memory_with_ai = lambda: False
ask_ai.run({"action": "ask", "service": "chatgpt", "question": "Plan my week"}, player=None)
check("off_sends_question_only", sent and "Ali" not in sent[-1] and "Plan my week" in sent[-1], sent)
cm.get_share_memory_with_ai = lambda: True
ask_ai.run({"action": "ask", "service": "claude", "question": "Plan my week"}, player=None)
check("on_sends_about_user", sent and "Ali" in sent[-1] and sent[-1].rstrip().endswith("Plan my week"), sent[-1:])

# default is off, and the setting round-trips through config_manager
import importlib
cm2 = importlib.reload(cm)
saved = {}
cm2._save_flag = lambda k, v: saved.__setitem__(k, v)
cm2.load_api_keys = lambda: dict(saved)
check("default_off", cm2.get_share_memory_with_ai() is False)
cm2.save_share_memory_with_ai(True)
check("setting_saves", cm2.get_share_memory_with_ai() is True, saved)

# ── 4. the switch in AI ACCOUNTS, the paste box in MEMORY ────────────────────
from PyQt6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)
state = {"on": False}
ov = ai_accounts.AiAccountsOverlay(check=lambda s: "in", has_npm=lambda: True,
                                   share_get=lambda: state["on"],
                                   share_set=lambda v: state.__setitem__("on", v))
check("switch_starts_off", ov.share_box.isChecked() is False)
ov.share_box.click()
check("switch_saves_on", state["on"] is True)

from gui.overlays import MemoryOverlay
mo = MemoryOverlay()
check("paste_button_exists", hasattr(mo, "paste_btn"))
mo.paste_btn.click(); app.processEvents()
mo.paste_box.setPlainText("- Likes nasi lemak\n- Supports JDT")
mo.paste_save.click()
for _ in range(10): app.processEvents(); time.sleep(0.02)
vals = [str(mm._entry_value(v)) for v in (mm.load_memory().get("notes") or {}).values()]
check("paste_saves_facts", any("nasi lemak" in v for v in vals) and any("JDT" in v for v in vals), vals)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
