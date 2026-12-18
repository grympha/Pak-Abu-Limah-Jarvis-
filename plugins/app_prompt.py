"""plugins/app_prompt.py - PAK ABU: put a prompt into the Claude or ChatGPT desktop app.

    "Ask Claude in the app: explain the B6 setup."
    "Send to ChatGPT: summarise today's gold news."

Both apps on this PC are agents that can act on the computer (Claude Code,
OpenAI Codex), so a prompt ALWAYS goes into a NEW chat - never into a chat the
user already has open.

  Claude   claude://claude.ai/new?q=... opens a new chat with the prompt typed
           in. The user presses send: Claude shows its own warning for
           typed-in prompts, and Pak Abu does not click past it.
  ChatGPT  bring the app to the front, Ctrl+N (new chat), paste, Enter. Held
           for the on-screen CONFIRM first (core/policy.py). Before every key
           the app must still be the front window, or nothing more is typed -
           a paste or Enter must never land in another program.

The reply is read in the app; this plugin cannot read it back.
"""
from __future__ import annotations

import time
from urllib.parse import quote

PLUGIN = {
    "name": "app_prompt",
    "description": (
        "Type a prompt into the user's Claude or ChatGPT DESKTOP APP, in a new chat. Use when the "
        "user says to send / type / ask something IN the Claude app or ChatGPT app. Claude: the "
        "prompt is typed in and the user presses send. ChatGPT: it is sent after the user's "
        "on-screen CONFIRM. The answer appears in that app, not here. To get an answer back "
        "spoken by Pak Abu, use ask_ai instead. Write 'prompt' as the user asked, in their words."),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "app": {"type": "STRING", "enum": ["claude", "chatgpt"]},
            "prompt": {"type": "STRING", "description": "The prompt to put in the app"},
        },
        "required": ["app", "prompt"],
    },
}

PROMPT_MAX = 4000
CHATGPT_APP_ID = r"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App"
CHATGPT_EXE = "chatgpt.exe"


# ── seams the tests replace ──────────────────────────────────────────────────
def _open_url(url: str) -> None:
    import os
    os.startfile(url)


def _find_window():
    """The ChatGPT app's main window handle, or None."""
    import ctypes
    import ctypes.wintypes as W
    import psutil
    pids = {p.pid for p in psutil.process_iter(["name"])
            if (p.info.get("name") or "").lower() == CHATGPT_EXE}
    if not pids:
        return None
    u = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def cb(h, _):
        pid = W.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value in pids and u.IsWindowVisible(h) and u.GetWindowTextLengthW(h) > 0:
            r = W.RECT()
            u.GetWindowRect(h, ctypes.byref(r))
            if r.right - r.left > 300:
                found.append(h)
        return True

    u.EnumWindows(cb, 0)
    return found[0] if found else None


def _launch() -> None:
    import subprocess
    subprocess.Popen(["explorer.exe", CHATGPT_APP_ID])


def _focus(h) -> None:
    import ctypes
    import pyautogui
    u = ctypes.windll.user32
    if u.IsIconic(h):
        u.ShowWindow(h, 9)                  # restore
    pyautogui.press("alt")                  # lets a background process take the front
    u.SetForegroundWindow(h)


def _is_front(h) -> bool:
    import ctypes
    return ctypes.windll.user32.GetForegroundWindow() == h


def _keys(*keys) -> None:
    import pyautogui
    if len(keys) == 1:
        pyautogui.press(keys[0])
    else:
        pyautogui.hotkey(*keys)


def _clip_get() -> str:
    import pyperclip
    return pyperclip.paste() or ""


def _clip_set(text: str) -> None:
    import pyperclip
    pyperclip.copy(text)


_sleep = time.sleep


# ── the work ─────────────────────────────────────────────────────────────────
def _app(name) -> str | None:
    n = str(name or "").lower()
    if "claude" in n:
        return "claude"
    if "chatgpt" in n or "chat gpt" in n or "codex" in n or "openai" in n:
        return "chatgpt"
    return None


def _to_claude(prompt: str) -> str:
    _open_url("claude://claude.ai/new?q=" + quote(prompt, safe=""))
    return ("I opened a new chat in the Claude app with your prompt typed in. "
            "Press send in Claude when you're ready.")


def _to_chatgpt(prompt: str) -> str:
    h = _find_window()
    if h is None:
        _launch()
        for _ in range(20):
            _sleep(0.75)
            h = _find_window()
            if h is not None:
                break
        if h is None:
            return "Not sent: the ChatGPT app did not open."
        _sleep(2.0)                          # let it finish drawing

    _focus(h)
    _sleep(0.6)
    if not _is_front(h):
        return "Not sent: I couldn't bring the ChatGPT app to the front. Click it once and ask again."

    saved = _clip_get()
    try:
        _keys("ctrl", "n")                   # always a new chat
        _sleep(1.5)
        if not _is_front(h):
            return "Not sent: another window took the front before I could type."
        _clip_set(prompt)
        _keys("ctrl", "v")
        _sleep(0.6)
        if not _is_front(h):
            return "Not sent: another window took the front before I pressed Enter."
        _keys("enter")
    finally:
        _sleep(0.3)
        try:
            _clip_set(saved)
        except Exception:
            pass
    return "Sent to the ChatGPT app in a new chat. The answer will be there."


def run(parameters: dict, player=None, session_memory=None) -> str:
    p = parameters or {}
    app = _app(p.get("app"))
    prompt = str(p.get("prompt") or "").strip()
    if app is None:
        return "I can type into the Claude or ChatGPT app. Which one?"
    if not prompt:
        return "What should I ask?"
    if len(prompt) > PROMPT_MAX:
        return f"That prompt is too long to type in ({len(prompt)} characters; the limit is {PROMPT_MAX})."
    try:
        out = _to_claude(prompt) if app == "claude" else _to_chatgpt(prompt)
    except Exception as e:
        out = ("Not sent: " if app == "chatgpt" else "") + f"I couldn't reach the {app} app ({e})."
    if player is not None:
        try:
            player.write_log(f"SYS: {out}")
        except Exception:
            pass
    return out
