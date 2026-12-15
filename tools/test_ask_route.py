"""Hard questions go to ChatGPT on the user's Plus account; small talk stays.

    python tools/test_ask_route.py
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

prompt = (ROOT / "core/prompt.txt").read_text(encoding="utf-8")
i = prompt.find("HARD QUESTIONS:")
check("rule_exists", i >= 0)
block = prompt[i:i + 1400] if i >= 0 else ""
low = block.lower()
check("rule_names_tool_and_service", "ask_ai" in block and "service='chatgpt'" in block, block[:300])
check("rule_lists_what_goes", all(w in low for w in ("research", "writing", "code")), block[:400])
check("rule_keeps_small_talk_local", "small talk" in low and "prayer" in low, block[:600])
check("rule_says_while_waiting", "while" in low and "wait" in low, block[:600])
check("rule_user_can_skip", "answer yourself" in low or "jawab sendiri" in low, block[:800])
check("rule_falls_back", "not signed in" in low or "fails" in low, block[:900])
check("rule_before_tools_list", i < prompt.find("[WHAT YOU CAN DO]"))

# the log line names whoever is speaking, not always Pak Abu
src = (ROOT / "plugins/ask_ai.py").read_text(encoding="utf-8")
check("log_uses_assistant_name", 'write_log(f"Pak Abu:' not in src and "get_assistant_name" in src)

import plugins.ask_ai as A
logs, said, shown = [], [], []
class P:
    def write_log(self, t): logs.append(t)
    def show_content(self, t, b): shown.append(t)
    def request_say(self, t): said.append(t)
import memory.config_manager as CM
CM.get_assistant_name = lambda: "Limah"
A._ask = lambda s, q: "Jawapan panjang."
import threading, time
r = A.run({"action": "ask", "service": "chatgpt", "question": "Terangkan inflasi"}, player=P())
for _ in range(50):
    if logs: break
    time.sleep(0.05)
check("returns_at_once", "ChatGPT" in r, r)
check("log_says_limah", logs and logs[0].startswith("Limah:"), logs)
check("answer_spoken", said and "ChatGPT answered" in said[0], said)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
