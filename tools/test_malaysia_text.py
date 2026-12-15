"""Malay window words (core/i18n.label, locales/ms.json) and the local prompt.

    python tools/test_malaysia_text.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from core import i18n   # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


label = getattr(i18n, "label", None)
check("label_exists", callable(label))
if callable(label):
    want = {"LISTENING": "MENDENGAR", "THINKING": "BERFIKIR", "PROCESSING": "MEMPROSES",
            "SPEAKING": "BERCAKAP", "MUTED": "SENYAP", "SLEEPING": "TIDUR",
            "CONFIRM": "SAHKAN", "CANCEL": "BATAL"}
    for en, ms in want.items():
        got = label(en, "ms")
        check(f"malay_{en.lower()}", got == ms, got)
    check("english_when_not_malay", label("LISTENING", "en") == "LISTENING", label("LISTENING", "en"))
    check("unknown_word_stays", label("SOMETHING_NEW", "ms") == "SOMETHING_NEW", label("SOMETHING_NEW", "ms"))
    check("odd_case_word", label("listening", "ms") == "MENDENGAR", label("listening", "ms"))

src = lambda f: (ROOT / f).read_text(encoding="utf-8")
check("hud_state_line_uses_label", "label(txt)" in src("gui/hud.py"))
check("state_chip_uses_label", "label(self._state)" in src("gui/widgets.py"))
ov = src("gui/overlays.py")
check("confirm_banner_uses_label", 'label("CONFIRM")' in ov and 'label("CANCEL")' in ov)

from memory.config_manager import load_api_keys   # noqa: E402
check("window_language_is_malay", load_api_keys().get("ui_language") == "ms", load_api_keys().get("ui_language"))

prompt = src("core/prompt.txt")
check("prompt_greets_by_time", all(w in prompt for w in ("Selamat pagi", "Selamat tengah hari", "Selamat petang", "Selamat malam")))
check("prompt_uses_malaysian_time", "Malaysian time" in prompt)
check("prompt_malaysian_news_first", all(w in prompt for w in ("Bernama", "The Star", "Berita Harian")))
check("prompt_points_to_malaysia_tool", "malaysia" in prompt and "prayer" in prompt)

check("dial_has_no_old_name", "MARK  LVIII" not in src("gui/hud.py"))
mainsrc = src("main.py")
check("online_log_uses_name", 'write_log("SYS: JARVIS online' not in mainsrc and 't("ui.log.online"' in mainsrc)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
