"""gui/rumah_theme.py: Rumah Kayu palettes, day/night mode, language switch.

    python tools/test_rumah_theme.py
"""
import os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

try:
    from gui import rumah_theme as R
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)
from gui import theme as T
from memory import config_manager as CM

HEX = re.compile(r"^#[0-9a-f]{6}$")
need = set(T._HUE_LINKED) | {"ACC", "ACC2", "GREEN", "RED", "MUTED_C", "AMB", "GREEN_D"}
for name, pal in (("MALAM", R.MALAM), ("SIANG", R.SIANG)):
    check(f"{name}_has_every_key", need <= set(pal), sorted(need - set(pal)))
    check(f"{name}_all_hex", all(HEX.match(v) for v in pal.values()), pal)

def lum(h):
    r, g, b = (int(h[i:i+2], 16) for i in (1, 3, 5)); return (0.2126*r + 0.7152*g + 0.0722*b) / 255
check("malam_is_dark", lum(R.MALAM["BG"]) < 0.15, R.MALAM["BG"])
check("siang_is_light", lum(R.SIANG["BG"]) > 0.55, R.SIANG["BG"])
check("siang_text_reads", lum(R.SIANG["TEXT"]) < 0.3, R.SIANG["TEXT"])

for h, want in ((6, "malam"), (7, "siang"), (12, "siang"), (18, "siang"), (19, "malam"), (23, "malam"), (0, "malam")):
    got = R.mode_for(h, "auto"); check(f"auto_{h:02d}_is_{want}", got == want, got)
check("forced_malam", R.mode_for(12, "malam") == "malam")
check("forced_siang", R.mode_for(23, "siang") == "siang")
check("junk_choice_is_auto", R.mode_for(23, "zzz") == "malam" and R.mode_for(9, None) == "siang")

R._current["mode"] = None
check("apply_malam_changes", R.apply_mode("malam") is True and T.C.BG == R.MALAM["BG"], T.C.BG)
check("mode_change_only_on_edge", R.apply_mode("malam") is False)
check("apply_siang_changes", R.apply_mode("siang") is True and T.C.BG == R.SIANG["BG"], T.C.BG)
R.apply_mode("malam")

# config choices
check("rumah_is_a_panels_choice", "rumah" in CM._UI_LOOK_CHOICES["panels"])
check("kl_is_default_panels", CM.UI_LOOK_DEFAULTS["panels"] == "kl" and "kl" in CM._UI_LOOK_CHOICES["panels"])
check("daymode_setting", CM.UI_LOOK_DEFAULTS.get("daymode") == "auto" and
      set(CM._UI_LOOK_CHOICES.get("daymode", ())) == {"auto", "malam", "siang"})
check("keris_and_pendekar_are_centres", {"keris", "pendekar"} <= set(CM.HUD_STYLES))

# language: saved through config_manager (replaced here), cache cleared
saved = {}
orig = CM.update_config
CM.update_config = lambda **kw: saved.update(kw)
try:
    from core import i18n
    R.set_language("ms")
    check("set_language_saves_ms", saved.get("ui_language") == "ms", saved)
    check("set_language_takes_effect", i18n.label("LISTENING") == "MENDENGAR", i18n.label("LISTENING"))
    R.set_language("en")
    check("set_language_back_to_en", saved.get("ui_language") == "en" and i18n.label("LISTENING") == "LISTENING",
          (saved, i18n.label("LISTENING")))
    R.set_language("fr")
    check("unknown_language_refused", saved.get("ui_language") == "en", saved)
finally:
    CM.update_config = orig
    i18n._tag_cache["tag"] = None

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
