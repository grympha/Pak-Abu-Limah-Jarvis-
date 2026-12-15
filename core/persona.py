"""core/persona.py — who the assistant is: Pak Abu or Limah.

A persona is a name, a Gemini Live voice and a manner, chosen together so the
three never disagree (a woman's voice calling herself Pak Abu). The choice is
saved as `persona`, plus `assistant_name` and `voice_name` so everything that
already reads those keeps working. The voice is fixed when the Live session
connects, so the caller reconnects after a change.
"""
from __future__ import annotations

PERSONAS = {
    "pakabu": {
        "name": "Pak Abu",
        "voice": "Charon",
        "personality": (
            "You are Pak Abu — a warm, respectful Malaysian uncle. Calm, polite, "
            "practical and brief; a light touch of humour, never at the user's expense."),
    },
    "limah": {
        "name": "Limah",
        "voice": "Sulafat",
        "personality": (
            "You are Limah — a gracious, warm-hearted Malaysian woman. Your voice is soft "
            "and lembut, your manner gentle and caring, like a kind kakak looking out for "
            "the family. Polite, practical and brief; a little playful warmth, never at the "
            "user's expense."),
    },
}
DEFAULT = "pakabu"


def _cfg() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def current() -> str:
    """The saved persona; from the saved name when none; else Pak Abu."""
    cfg = _cfg()
    key = str(cfg.get("persona") or "").strip().lower()
    if key in PERSONAS:
        return key
    name = str(cfg.get("assistant_name") or "").strip().lower()
    for k, p in PERSONAS.items():
        if p["name"].lower() == name:
            return k
    return DEFAULT


def personality(key: str | None = None) -> str:
    return PERSONAS.get(key or current(), PERSONAS[DEFAULT])["personality"]


def choose(key: str) -> dict | None:
    """Save the persona, its name and its voice. None for an unknown key."""
    key = str(key or "").strip().lower()
    p = PERSONAS.get(key)
    if not p:
        return None
    from memory.config_manager import update_config
    update_config(persona=key, assistant_name=p["name"], voice_name=p["voice"])
    return p
