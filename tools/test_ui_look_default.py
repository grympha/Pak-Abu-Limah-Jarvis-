"""The KL city look is the default, and an old saved Rumah Kayu look moves to it
(the LOOK page has no layout choice any more, so a saved "rumah" only ever came
from the old default). Never writes the real config.

    python tools/test_ui_look_default.py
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

from memory import config_manager as CM
CM.update_config = CM._save_flag = CM.save_ui_look = lambda *a, **k: None
saved = {}
CM.load_api_keys = lambda: saved

check("default_is_kl", CM.UI_LOOK_DEFAULTS["panels"] == "kl")
saved.clear()
check("nothing_saved_kl", CM.get_ui_look()["panels"] == "kl")
saved.update(ui_look={"panels": "rumah", "motion": "calm"})
look = CM.get_ui_look()
check("old_rumah_becomes_kl", look["panels"] == "kl", look["panels"])
check("other_choices_kept", look["motion"] == "calm", look["motion"])
saved.update(ui_look={"panels": "kl"})
check("kl_stays_kl", CM.get_ui_look()["panels"] == "kl")

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
