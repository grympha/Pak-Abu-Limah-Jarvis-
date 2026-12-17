"""gui/rumah_theme.py — the Rumah Kayu look's colours, day/night mode and the
window language switch.

MALAM: dark teak at night. SIANG: light wood by day. Both fill the same keys
of the C palette, so everything already drawn from C follows. AUTO picks by
Malaysian clock: siang 07:00–18:59.

Only called on the Qt thread (palette swaps restyle widgets).
"""
from __future__ import annotations

from gui import theme as _T
from gui.theme import C

MALAM: dict[str, str] = {
    "BG": "#1d1008", "PANEL": "#26150a", "PANEL2": "#2c190c", "DARK": "#140a04", "BAR_BG": "#2a170b",
    "BORDER": "#4a2f16", "BORDER_B": "#8a6224", "BORDER_A": "#5e3f19",
    "PRI": "#e0b04f", "PRI_DIM": "#a07a32", "PRI_GHO": "#3a2510",
    "TEXT": "#f6ead2", "TEXT_DIM": "#8f7a5c", "TEXT_MED": "#c7b08a", "WHITE": "#fff6e6",
    "ACC": "#c8323a", "ACC2": "#f0c86a", "GREEN": "#3fc1a5", "GREEN_D": "#2a8f79",
    "RED": "#e04848", "MUTED_C": "#e0606a", "AMB": "#f0b040",
}
SIANG: dict[str, str] = {
    "BG": "#d9b585", "PANEL": "#f3e4c8", "PANEL2": "#ecd8b4", "DARK": "#c79c64", "BAR_BG": "#e6cfa6",
    "BORDER": "#c59a62", "BORDER_B": "#8a5a12", "BORDER_A": "#b08243",
    "PRI": "#8a5a12", "PRI_DIM": "#a0773a", "PRI_GHO": "#ead7b2",
    "TEXT": "#2a1708", "TEXT_DIM": "#85613a", "TEXT_MED": "#5a3a1c", "WHITE": "#1c0f05",
    "ACC": "#a51d24", "ACC2": "#9a6a10", "GREEN": "#0f8f77", "GREEN_D": "#0b6e5c",
    "RED": "#b3262c", "MUTED_C": "#b03040", "AMB": "#a86a00",
}
# KL: the city screen's dark teal glass with jade lines and gold, as in its mockup.
# Not a day/night choice of its own: the KL screen puts it on once and keeps it.
KL: dict[str, str] = {
    "BG": "#04161d", "PANEL": "#06232a", "PANEL2": "#0a2c33", "DARK": "#021015", "BAR_BG": "#062028",
    "BORDER": "#123c40", "BORDER_B": "#2a8a80", "BORDER_A": "#1c5c58",
    "PRI": "#4fe3d0", "PRI_DIM": "#2f9c8f", "PRI_GHO": "#0c3438",
    "TEXT": "#e9f4f2", "TEXT_DIM": "#8fb3ae", "TEXT_MED": "#c3dcd8", "WHITE": "#ffffff",
    "ACC": "#f0b84a", "ACC2": "#9fd0ff", "GREEN": "#4fe3d0", "GREEN_D": "#2a9c8f",
    "RED": "#e5484d", "MUTED_C": "#e5606a", "AMB": "#f0b84a",
}
PALETTES = {"malam": MALAM, "siang": SIANG, "kl": KL}
LANGUAGES = ("en", "ms")

_current: dict = {"mode": None}


def mode_for(hour: int, choice) -> str:
    """'malam' or 'siang' for an hour of the day (0-23) and the user's choice."""
    c = str(choice or "auto").lower()
    if c in PALETTES:
        return c
    try:
        h = int(hour)
    except (TypeError, ValueError):
        h = 12
    return "siang" if 7 <= h < 19 else "malam"


def apply_mode(mode: str) -> bool:
    """Put a palette on C and restyle the live widgets. True when it changed."""
    mode = mode if mode in PALETTES else "malam"
    if _current["mode"] == mode:
        return False
    keys = list(PALETTES[mode])
    old = {k: getattr(C, k) for k in keys}
    for k, v in PALETTES[mode].items():
        setattr(C, k, v)
    _current["mode"] = mode
    try:
        _T.retheme_all_widgets(old, {k: getattr(C, k) for k in keys})
    except Exception as e:                       # cosmetic: never fatal
        print(f"[Rumah] restyle skipped: {e}")
    return True


def current_mode() -> str | None:
    return _current["mode"]


def language() -> str:
    try:
        from core import i18n
        tag = i18n.current()
    except Exception:
        tag = "en"
    return tag if tag in LANGUAGES else "en"


def set_language(tag: str) -> None:
    """Save the window language (en / ms) and make it take effect at once."""
    tag = str(tag or "").lower()
    if tag not in LANGUAGES:
        return
    from memory.config_manager import update_config
    update_config(ui_language=tag)
    try:
        import time
        from core import i18n
        i18n._tag_cache["tag"], i18n._tag_cache["at"] = tag, time.monotonic()
    except Exception:
        pass
