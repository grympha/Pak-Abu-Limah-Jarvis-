"""Which tool calls Pak Abu holds for on-screen confirmation (core/policy.py).

    python tools/test_policy.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


from core import policy  # noqa: E402

G = policy.classify

g = G("send_message", {"receiver": "Ali", "message_text": "see you at 3", "platform": "WhatsApp"})
check("send_message_always", g is not None and "Ali" in g.title and "see you at 3" in g.detail, g)
check("send_message_title_names_platform", g is not None and "WhatsApp" in g.title, g)

check("delete_gated", G("file_controller", {"action": "delete", "path": "C:/x/report.docx"}) is not None)

tmp = Path(tempfile.mkdtemp())
new = tmp / "new.txt"
check("write_new_file_not_gated", G("file_controller", {"action": "write", "path": str(new)}) is None)
old = tmp / "old.txt"
old.write_text("keep me", encoding="utf-8")
gw = G("file_controller", {"action": "write", "path": str(old)})
check("write_existing_gated", gw is not None and "old.txt" in gw.title, gw)
check("read_not_gated", G("file_controller", {"action": "read", "path": str(old)}) is None)

check("open_app_not_gated", G("open_app", {"app_name": "chrome"}) is None)
check("browser_go_to_not_gated", G("browser_control", {"action": "go_to", "url": "https://x.com/post"}) is None)

def click(text):
    return G("browser_control", {"action": "smart_click", "description": text})

check("browser_word_boundaries: Postcode", click("Postcode field") is None)
check("browser_word_boundaries: Compose", click("Compose") is None)
check("browser_word_boundaries: Post", click("Post") is not None)
check("browser_word_boundaries: Pay now", click("Pay now button") is not None)
check("browser_word_boundaries: Place order", click("Place order") is not None)
check("browser_click_text_field_used", G("browser_control", {"action": "click", "text": "Submit"}) is not None)
check("browser_click_selector_used", G("browser_control", {"action": "click", "selector": "#checkout-btn"}) is not None)
check("browser_plain_link_not_gated", click("Next page") is None)
check("fill_form_gated", G("browser_control", {"action": "fill_form"}) is not None)

check("shift_delete_gated", G("computer_control", {"action": "hotkey", "keys": "shift+delete"}) is not None)
check("shift_del_gated", G("computer_control", {"action": "hotkey", "keys": "Shift + Del"}) is not None)
check("plain_delete_key_not_gated", G("computer_control", {"action": "press", "key": "delete"}) is None)
check("screen_click_risky_gated", G("computer_control", {"action": "screen_click", "description": "the Send button"}) is not None)
check("screen_click_plain_not_gated", G("computer_control", {"action": "screen_click", "description": "the Chrome icon"}) is None)

check("bad_params_never_raise", G("file_controller", None) is None and G("browser_control", {"action": 5}) is None)
long = G("send_message", {"receiver": "A" * 500, "message_text": "b" * 2000})
check("lengths_capped", long is not None and len(long.title) <= 120 and len(long.detail) <= 300, long)

# review fixes: the handler's real target is path/name
gw = G("file_controller", {"action": "write", "path": str(tmp), "name": "old.txt"})
check("write_path_plus_name_gated", gw is not None and "old.txt" in gw.title, gw)
gd = G("file_controller", {"action": "delete", "path": str(tmp), "name": "old.txt"})
check("delete_title_names_file", gd is not None and "old.txt" in gd.title and str(tmp) in gd.detail, gd)
check("create_file_over_existing_gated",
      G("file_controller", {"action": "create_file", "path": str(tmp), "name": "old.txt"}) is not None)
check("create_new_file_not_gated",
      G("file_controller", {"action": "create_file", "path": str(tmp), "name": "brand_new.txt"}) is None)
check("shift_delete_list_gated", G("computer_control", {"action": "hotkey", "keys": ["shift", "delete"]}) is not None)
check("shiftleft_delete_gated", G("computer_control", {"action": "hotkey", "keys": "shiftleft+delete"}) is not None)
check("code_helper_run_gated", G("code_helper", {"action": "run", "file_path": "x.py"}) is not None)
check("code_helper_build_gated", G("code_helper", {"action": "build", "description": "a game"}) is not None)
check("code_helper_write_not_gated", G("code_helper", {"action": "write", "description": "a game"}) is None)
check("file_processor_run_gated", G("file_processor", {"action": "run", "file_path": "x.py"}) is not None)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
