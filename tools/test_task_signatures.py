"""Background tasks must keep working on Gemini after a turn came from another
provider (core/tasks/brain.py).

Gemini 3 refuses a history whose function calls carry no thought signature.
Calls made by a fallback provider (Groq, Mistral, ...) never have one, so one
fallback turn used to make every Gemini model refuse the task for good. A call
without its own signature now carries Google's documented placeholder.

    python tools/test_task_signatures.py

No network: only the history conversion is tested.
"""
import base64, os, sys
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

from core.tasks import brain

real = base64.b64encode(b"real-signature").decode("ascii")
turns = [
    {"role": "user", "text": "How tall is KLCC?"},
    {"role": "model", "text": "", "calls": [{"id": "a", "name": "search_web", "args": {"q": "KLCC"}, "sig": real}]},
    {"role": "tool", "results": [{"id": "a", "name": "search_web", "result": "451.9 m"}]},
    {"role": "model", "text": "", "calls": [                      # from Groq: no signature
        {"id": "b", "name": "fetch_page", "args": {"url": "x"}, "sig": ""},
        {"id": "c", "name": "fetch_page", "args": {"url": "y"}}]},
    {"role": "tool", "results": [{"id": "b", "name": "fetch_page", "result": "ok"},
                                 {"id": "c", "name": "fetch_page", "result": "ok"}]},
]

def sigs(contents):
    return [p.thought_signature for c in contents for p in c.parts if p.function_call]

s = sigs(brain.to_gemini(turns))
check("own_signature_kept", s[0] == b"real-signature", s)
check("unsigned_calls_get_placeholder", s[1] == brain.SKIP_SIGNATURE and s[2] == brain.SKIP_SIGNATURE, s)

s = sigs(brain.to_gemini(turns, signatures=False))
check("without_signatures_all_placeholder", s and all(x == brain.SKIP_SIGNATURE for x in s), s)
check("placeholder_is_googles", brain.SKIP_SIGNATURE == b"skip_thought_signature_validator")

# the history itself is not changed (it may continue on another provider)
check("stored_turns_untouched", turns[3]["calls"][0]["sig"] == "" and "sig" not in turns[3]["calls"][1])
check("openai_history_has_no_signature", "thought" not in str(brain.to_openai(turns, "sys")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
