"""A request carrying a picture goes only to models that can see it: never a
text-only provider (Groq answered 'I can't view images'), and the Live rung
gets the picture as a real image part instead of dropping it.

    python tools/test_image_routing.py
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from PIL import Image
from core import gemini as G

calls = []
G._provider_rungs = lambda tier: ("prov:openai_compat@groq",)
G._provider_first = lambda: True
G.api_key = lambda: "test-key"
G.usable_rungs = lambda ladder: list(ladder)
def prov(model, contents, config, timeout_ms):
    calls.append(("prov", model)); return "provider-reply"
def live(contents, config, timeout_ms, key):
    calls.append(("live", G._to_live_parts(contents))); return "live-reply"
G._provider_call, G._live_call = prov, live

img = Image.new("RGB", (8, 8), "white")

calls.clear()
r = G.call(["read this", img], tier=G.SMART)
check("picture_skips_text_provider", calls and calls[0][0] == "live", calls)
parts = calls[0][1] if calls and calls[0][0] == "live" else []
check("live_gets_image_part", any("inline_data" in p and p["inline_data"]["mime_type"] == "image/png"
                                  for p in parts), parts)

calls.clear()
r = G.call("just text", tier=G.SMART)
check("text_still_provider_first", calls and calls[0] == ("prov", "prov:openai_compat@groq"), calls)

check("detects_pil", G._carries_image(["x", img]))
check("text_not_image", not G._carries_image(["x", "y"]))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
