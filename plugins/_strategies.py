"""plugins/_strategies.py — the user's own trading rules, one entry per symbol.

Kept apart from memory/long_term.json because memory cuts every fact at 380
characters, and a strategy cut in half is a different strategy. Read by
ask_ai so ChatGPT or Claude judge the market by the user's rules, not by
whatever they imagine "my strategy" to be. Plain text, the user's words.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "memory" / "strategies.json"
MAX_CHARS = 4000
_LOCK = threading.Lock()


def key(symbol: str) -> str:
    """'gold', 'XAUUSD', 'xauusd.pro' -> 'XAUUSD'."""
    raw = str(symbol or "").strip()
    try:
        from plugins.mt5_analyst import _ALIASES
        raw = _ALIASES.get(raw.lower(), raw)
    except Exception:
        pass
    k = re.sub(r"[^A-Z0-9]", "", raw.upper().split(".")[0])
    return k[:20]


def _read() -> dict:
    try:
        d = json.loads(PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def load(symbol: str) -> str | None:
    k = key(symbol)
    if not k:
        return None
    with _LOCK:
        d = _read()
    for name, entry in d.items():
        if name == k or (len(name) >= 3 and k.startswith(name)):
            text = entry.get("text") if isinstance(entry, dict) else None
            return text if isinstance(text, str) and text.strip() else None
    return None


def save(symbol: str, text: str) -> str:
    k = key(symbol)
    text = str(text or "").strip()
    if not k:
        raise ValueError("which symbol is this strategy for?")
    if not text:
        raise ValueError("the strategy text is empty")
    if len(text) > MAX_CHARS:
        raise ValueError(f"that is {len(text)} characters; keep it under {MAX_CHARS}")
    with _LOCK:
        d = _read()
        d[k] = {"text": text, "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(PATH)
    return k
