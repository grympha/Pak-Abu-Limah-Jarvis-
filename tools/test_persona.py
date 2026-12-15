"""core/persona.py: choose Pak Abu or Limah — name, voice and manner together.

    python tools/test_persona.py

Changes no settings: config writes go to a fake.
"""
import os, sys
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

from memory import config_manager as CM
saved = {}
CM.update_config = lambda **kw: saved.update(kw)
fake_cfg = {}
CM.load_api_keys = lambda: dict(fake_cfg)

try:
    from core import persona as P
except Exception as e:
    check("module_imports", False, e); print(f"\n{fails} FAILED"); sys.exit(1)

check("two_personas", set(P.PERSONAS) == {"pakabu", "limah"}, list(P.PERSONAS))
check("pakabu_name_voice", P.PERSONAS["pakabu"]["name"] == "Pak Abu" and P.PERSONAS["pakabu"]["voice"] == "Charon")
check("limah_name_voice", P.PERSONAS["limah"]["name"] == "Limah" and P.PERSONAS["limah"]["voice"] == "Despina")
check("limah_voice_allowed", "Despina" in CM.AVAILABLE_VOICES)
check("limah_is_a_woman", "woman" in P.PERSONAS["limah"]["personality"].lower()
      and "uncle" not in P.PERSONAS["limah"]["personality"].lower())
check("pakabu_is_an_uncle", "uncle" in P.PERSONAS["pakabu"]["personality"].lower())

fake_cfg.clear(); fake_cfg.update(assistant_name="Pak Abu")
check("default_pakabu", P.current() == "pakabu", P.current())
fake_cfg.update(persona="limah")
check("saved_limah", P.current() == "limah", P.current())
fake_cfg.clear(); fake_cfg.update(assistant_name="Limah")
check("infer_limah_from_name", P.current() == "limah", P.current())
fake_cfg.clear(); fake_cfg.update(persona="nonsense", assistant_name="Bob")
check("junk_falls_back", P.current() == "pakabu", P.current())

r = P.choose("limah")
check("choose_saves_all_three", saved == {"persona": "limah", "assistant_name": "Limah", "voice_name": "Despina"}, saved)
check("choose_returns_persona", r and r["name"] == "Limah", r)
saved.clear()
check("choose_unknown_refused", P.choose("zz") is None and saved == {}, saved)
P.choose("pakabu")
check("choose_back", saved.get("assistant_name") == "Pak Abu" and saved.get("voice_name") == "Charon", saved)

prompt = (ROOT / "core/prompt.txt").read_text(encoding="utf-8")
check("prompt_has_token", "{personality}" in prompt)
check("prompt_no_hardcoded_pak_abu", "You are Pak Abu" not in prompt)
import main as M
fake_cfg.clear(); fake_cfg.update(persona="limah")
out = M._render_prompt(prompt, {"personality": P.personality(), "assistant_name": "Limah"})
check("rendered_limah_prompt", "Pak Abu" not in out and "Limah" in out and "woman" in out.lower(), out[:400])

# words for the Look row
import json
en = json.loads((ROOT / "locales/en.json").read_text(encoding="utf-8"))
ms = json.loads((ROOT / "locales/ms.json").read_text(encoding="utf-8"))
check("look_row_words", en.get("rumah.look.persona") == "VOICE" and ms.get("rumah.look.persona") == "SUARA",
      (en.get("rumah.look.persona"), ms.get("rumah.look.persona")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
