"""Risky browser clicks (Publish, Schedule, Delete, Send, Pay...) wait for
CONFIRM; ordinary ones (Preview, Next) click at once. No real browser.

    python tools/test_browser_confirm.py
"""
import asyncio, os, sys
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

import actions.browser_control as B
from core import confirm

# ── which words count ────────────────────────────────────────────────────────
for label in ("Publish", "Schedule post", "Delete", "Send", "Submit", "Pay now",
              "Place order", "Remove user", "Terbitkan", "Padam", "Hantar", "Jadualkan",
              "Save & Publish", "Confirm payment", "Unpublish"):
    check(f"risky:{label}", B._risky(label), label)
for label in ("Preview", "Next", "Save draft", "Edit", "Analytics", "Postcode",
              "Settings", "Reports", "", None):
    check(f"safe:{label}", not B._risky(label), label)

# ── the dispatcher, with a fake browser session ─────────────────────────────
clicked, asked = [], []
class FakeSess:
    labels = {"#go": "Delete forever", "#prev": "Preview"}
    enter = ""
    def run(self, coro, timeout=60): return asyncio.run(coro)
    async def click(self, selector=None, text=None):
        clicked.append(selector or text); return f"Clicked {selector or text}"
    async def smart_click(self, d): clicked.append(d); return f"Clicked {d}"
    async def press(self, k): clicked.append(k); return f"Pressed {k}"
    async def label_for(self, sel):
        if sel not in self.labels: raise RuntimeError("gone")
        return self.labels[sel]
    async def enter_label(self): return self.enter
    async def get_url(self): return "https://cms.example/posts/7"
sess = FakeSess()
B._registry.get = lambda browser=None: sess
B._registry.pop_native_url = lambda: None
def fake_request(key, title, detail, run, report=None, **k):
    asked.append({"title": title, "detail": detail, "run": run, "report": report})
    return "[CONFIRMATION_PENDING] " + title
confirm.request = fake_request

def call(**p):
    clicked.clear(); asked.clear()
    return B.browser_control(p)

r = call(action="click", text="Publish")
check("publish_waits", not clicked and asked and "Publish" in asked[0]["title"], (clicked, asked, r))
check("publish_pending_reply", r.startswith("[CONFIRMATION_PENDING]"), r)
check("detail_has_page", asked and "cms.example" in asked[0]["detail"], asked and asked[0]["detail"])
out = asked[0]["run"]()
check("confirm_then_clicks", clicked == ["Publish"] and "Clicked" in out, (clicked, out))

r = call(action="click", text="Preview")
check("preview_clicks_now", clicked == ["Preview"] and not asked, (clicked, asked))

r = call(action="click", selector="#go")
check("selector_label_checked", not clicked and asked and "Delete forever" in asked[0]["title"], (clicked, asked))
r = call(action="click", selector="#prev")
check("safe_selector_clicks", clicked == ["#prev"] and not asked, (clicked, asked))
r = call(action="click", selector="#unknown")
check("unreadable_selector_asks", not clicked and asked, (clicked, asked))

r = call(action="smart_click", description="Schedule button")
check("smart_click_gated", not clicked and asked, (clicked, asked))
r = call(action="smart_click", description="Next")
check("smart_click_safe", clicked == ["Next"] and not asked)

sess.enter = "Submit"
r = call(action="press", key="Enter")
check("enter_in_risky_form_gated", not clicked and asked, (clicked, asked))
sess.enter = ""
r = call(action="press", key="Enter")
check("enter_plain_ok", clicked == ["Enter"] and not asked)
sess.enter = "Submit"
r = call(action="press", key="Tab")
check("other_keys_ok", clicked == ["Tab"] and not asked)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
