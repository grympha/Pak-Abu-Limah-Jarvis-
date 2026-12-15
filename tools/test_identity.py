"""Pak Abu's name shows everywhere the user sees or hears one.

    python tools/test_identity.py
"""
import os
import re
import sys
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


from memory.config_manager import get_assistant_name, get_voice  # noqa: E402
from gui.theme import APP_VERSION                                 # noqa: E402

check("config_name", get_assistant_name() in ("Pak Abu", "Limah"), get_assistant_name())
from core.persona import PERSONAS as _P, current as _cur
check("config_voice_matches_persona", get_voice() == _P[_cur()]["voice"], (get_voice(), _cur()))
check("theme_label", APP_VERSION == "PAK ABU", APP_VERSION)

prompt = (ROOT / "core" / "prompt.txt").read_text(encoding="utf-8")
from core.persona import PERSONAS
check("prompt_has_personality", "PERSONALITY: {personality}" in prompt and "Malay" in prompt
      and "Pak Abu" in PERSONAS["pakabu"]["personality"])

# Visible text only: storage keys (jarvis_token / jarvis_key) and the AES salt
# stay as they are, or a paired phone would have to pair again.
KEEP = re.compile(r"jarvis_device_token|jarvis_token|jarvis_key|JARVIS-DASHBOARD-v1|speaker === 'jarvis'")
for f in ("app.html", "login.html"):
    text = (ROOT / "dashboard" / "static" / f).read_text(encoding="utf-8")
    left = [ln.strip() for ln in text.splitlines()
            if re.search(r"jarvis", KEEP.sub("", ln), re.IGNORECASE)]
    check(f"dashboard_visible_name: {f} has no Jarvis", not left, left[:3])
    check(f"dashboard_visible_name: {f} says Pak Abu", "Pak Abu" in text)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
