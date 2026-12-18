"""plugins/folder_holo.py — show one of the user's own folders as a 3D hologram
in Pak Abu's window, and move around it by voice (hand gestures work too).

Browse, preview and open only. The folder rules (which folders, which files
may open in their app) live in core/folder_view.py; the window does the
showing. Nothing here touches Qt, and nothing deletes, moves or runs anything.
"""
from __future__ import annotations

from core import folder_view

PLUGIN = {
    "name": "folder_holo",
    "description": (
        "Show one of the user's own folders (Downloads, Documents, Desktop, Pictures, Videos, "
        "Music, a folder inside their home, or another local hard drive such as D: and the "
        "folders on it) as a floating hologram in Pak Abu's window, e.g. 'buka folder Downloads', "
        "'show my D drive', 'buka D:\\Projects'. Then: next / previous page, "
        "pick N (preview tile N: PDF pages, pictures, text, Word/Excel/PowerPoint words), "
        "back (up a folder, or from a preview to the tiles), open_app (open the previewed file "
        "in its Windows app), close. Hand gestures do the same: point, pinch, swipe. "
        "Browse, preview and open only: it never deletes, moves, renames or copies files and "
        "never runs programs."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING",
                       "enum": ["open", "next", "previous", "pick", "back", "open_app", "close"],
                       "description": "What to do with the folder hologram"},
            "folder": {"type": "STRING",
                       "description": "For open: the folder as the user said it, e.g. 'downloads', "
                                      "'muat turun', 'documents', 'D drive', or a path such as "
                                      "'D:\\Projects'"},
            "number": {"type": "INTEGER", "description": "For pick: the tile number shown (1-12)"},
        },
        "required": ["action"],
    },
}

_COMMANDS = ("next", "previous", "back", "open_app")


def _is_open(player) -> bool:
    try:
        return bool(player.folder_is_open())
    except Exception:
        return False


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "").strip().lower()
        if action == "open":
            spoken = str(p.get("folder") or "").strip()
            if not spoken:
                return "Which folder should I show — Downloads, Documents, Desktop, Pictures?"
            target = folder_view.resolve(spoken)
            if target is None:
                return ("I can only show your own folders — your home, Desktop, Documents, "
                        "Downloads, Pictures, Videos, Music, or another hard drive such as D:. "
                        f"I can't show '{spoken[:60]}'.")
            label = f"{target.name} folder" if target.name else f"{str(target).rstrip(chr(92))} drive"
            if player is None:
                return f"I'd show your {label}, but the window isn't here."
            player.show_folder(str(target))
            return f"Here's your {label}. Point and pinch, or say pick and a number."
        if action not in _COMMANDS + ("pick", "close"):
            return "I can open, page through, pick, go back, open in its app, or close a folder."
        if player is None or not _is_open(player):
            return "Open a folder first — say 'buka folder Downloads'."
        if action == "close":
            player.hide_folder()
            return "Folder closed."
        if action == "pick":
            n = p.get("number")
            try:
                n = int(n)
            except (TypeError, ValueError):
                return "Which tile number?"
            player.folder_command("pick", str(n))
            return f"Showing tile {n}."
        player.folder_command(action, "")
        return {"next": "Next page.", "previous": "Previous page.", "back": "Back.",
                "open_app": "Opening it in its app."}[action]
    except Exception as e:
        return f"The folder hologram didn't work ({e})."
