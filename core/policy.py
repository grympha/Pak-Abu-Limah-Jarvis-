"""
core/policy.py — which tool calls Pak Abu holds for an on-screen CONFIRM.

Pak Abu acts on what it hears, and it sometimes mishears. Anything that cannot
be taken back, or that leaves this machine, waits for the user to press
CONFIRM on the HUD (core/confirm.py). Everything else runs at once — an
assistant that asks before opening an app is one nobody uses.

`classify(tool, params)` is the whole policy: a Gate (what the banner says) or
None. `guard(...)` applies it; the action and plugin registries call guard on
every run, so voice, plugins, routines, tasks and the phone dashboard all pass
through the same check.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

TITLE_MAX = 120
DETAIL_MAX = 300

# Words on a web button or screen target that mean "this does something
# that cannot be undone or leaves the machine". Matched as whole words.
RISKY_WORDS: tuple[str, ...] = (
    "submit", "pay", "pay now", "buy", "buy now", "checkout", "check out",
    "place order", "order now", "publish", "post", "send", "confirm",
    "delete", "remove", "purchase", "transfer", "withdraw", "deposit",
)

_RISKY_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in
                       sorted(RISKY_WORDS, key=len, reverse=True)) + r")\b",
    re.IGNORECASE,
)

_SHIFT_DELETE = re.compile(r"shift\w*\s*\+\s*del(?:ete)?\b", re.IGNORECASE)


def _keys_text(*vals) -> str:
    """Key combos as one 'a+b' string, whether given as text or a list."""
    parts = []
    for v in vals:
        if isinstance(v, (list, tuple)):
            parts.append("+".join(str(x) for x in v))
        elif v:
            parts.append(str(v))
    return " ".join(parts)


@dataclass(frozen=True)
class Gate:
    title: str
    detail: str


def _gate(title: str, detail: str = "") -> Gate:
    return Gate(str(title)[:TITLE_MAX], str(detail)[:DETAIL_MAX])


def _risky(text: str) -> Optional[str]:
    """The risky word in `text`, or None. '-' and '_' count as spaces, so a
    selector like '#checkout-btn' is read as words."""
    m = _RISKY_RE.search(re.sub(r"[-_]", " ", text or ""))
    return m.group(0) if m else None


def _target(raw: str, name: str = "") -> Path:
    """The path file_controller will act on: path, then name inside it - the
    same `base / name` every one of its handlers builds."""
    try:
        from actions.file_controller import _resolve_path
        base = _resolve_path(raw)
    except Exception:
        base = Path(raw or ".").expanduser()
    return (base / name) if name else base


def _is_file(p: Path) -> bool:
    try:
        return p.is_file()
    except OSError:
        return False


def classify(tool: str, params: dict) -> Optional[Gate]:
    """A Gate when this call must be confirmed on screen, else None.
    Never raises: a call it cannot read is not gated by this module."""
    try:
        return _classify(str(tool or ""), params if isinstance(params, dict) else {})
    except Exception as e:
        print(f"[Policy] could not classify {tool}: {e}")
        return None


def _classify(tool: str, p: dict) -> Optional[Gate]:
    action = str(p.get("action") or "").strip().lower()

    if tool == "send_message":
        who = str(p.get("receiver") or "someone").strip()
        platform = str(p.get("platform") or "WhatsApp").strip()
        return _gate(f"Send {platform} message to {who}",
                     f"“{str(p.get('message_text') or '').strip()}”")

    if tool == "email" and action in ("reply", "send"):
        from plugins.email_gmail import describe_send
        return _gate(*describe_send(p))

    if tool == "app_prompt":
        # Claude only types the prompt in (the user presses send); ChatGPT sends.
        from plugins.app_prompt import _app
        app = _app(p.get("app"))
        if app not in ("chatgpt", "grok") or action == "list":
            return None
        prompt = str(p.get("prompt") or "").strip()
        if action == "open":
            if not prompt:
                return None                      # only opens a chat
            chat = str(p.get("chat") or "").strip()
            if app == "grok":
                return _gate(f"Send to {chat[:50]} in Grok Bot", f"“{prompt}”")
            return _gate(f"Send prompt to ChatGPT chat “{chat[:50]}”", f"“{prompt}”")
        if app == "grok":
            # no bot given: the one the sentence names, else none (the plugin asks)
            from plugins.app_prompt import _grok_target
            target = _grok_target(prompt)
            return _gate(f"Send to {target} in Grok Bot", f"“{prompt}”") if target else None
        return _gate("Send prompt to the ChatGPT app", f"“{prompt}”")

    if tool == "file_controller":
        raw = str(p.get("path") or "").strip()
        name = str(p.get("name") or "").strip()
        target = _target(raw, name)
        shown = target.name or str(target)
        if action == "delete":
            return _gate(f"Delete {shown}", str(target))
        if action in ("write", "create_file") and _is_file(target):
            return _gate(f"Overwrite {shown}", f"{target} — its current content will be replaced.")
        return None

    if tool == "code_helper" and action in ("run", "build"):
        what = str(p.get("file_path") or p.get("description") or "the code").strip()
        verb = "Run" if action == "run" else "Build and run"
        return _gate(f"{verb} code: {what[:60]}", "Runs a program on this computer.")

    if tool == "file_processor" and action == "run":
        what = str(p.get("file_path") or "the file").strip()
        return _gate(f"Run {Path(what).name or what}", f"{what} — runs a program on this computer.")

    if tool == "browser_control":
        if action == "fill_form":
            return _gate("Fill in and submit a web form", "Pak Abu will fill the form on the current page.")
        if action in ("click", "smart_click"):
            target = " ".join(str(p.get(k) or "") for k in ("description", "text", "selector")).strip()
            word = _risky(target)
            if word:
                return _gate(f"Click “{target[:60]}” in the browser",
                             f"This looks like a '{word.lower()}' action on a website.")
        return None

    if tool == "computer_control":
        if action in ("hotkey", "press"):
            keys = _keys_text(p.get("keys"), p.get("key"))
            if _SHIFT_DELETE.search(keys):
                return _gate("Permanently delete the selection",
                             "Shift+Delete skips the Recycle Bin.")
        if action == "screen_click":
            target = str(p.get("description") or "")
            word = _risky(target)
            if word:
                return _gate(f"Click “{target[:60]}” on screen",
                             f"This looks like a '{word.lower()}' action.")
        return None

    return None


# ── Applying it ──────────────────────────────────────────────────────────────

def _print_say(text: str) -> None:
    print(f"[Policy] {text}")


_say: Callable[[str], None] = _print_say
_seq = 0
_seq_lock = threading.Lock()


def bind_reporter(say: Optional[Callable[[str], None]]) -> None:
    """How a confirmed or cancelled action is told to the user once it has
    happened. main.py binds Pak Abu's speech channel (plugin_say)."""
    global _say
    _say = say or _print_say


def _speak(text: str) -> None:
    try:
        _say(text)
    except Exception as e:
        print(f"[Policy] could not report: {e}")


def guard(tool: str, params: dict, execute: Callable[[], str]) -> str:
    """Run `execute` now, or hold it behind the on-screen CONFIRM when the call
    is risky. `execute` is the raw call, so a confirmed run is never gated
    again."""
    gate = classify(tool, params)
    if gate is None:
        return execute()

    from core import confirm
    global _seq
    with _seq_lock:
        _seq += 1
        key = f"{tool}:{_seq}"

    def _report(result: str) -> None:
        _speak(f"Tell the user in one short sentence: done — {gate.title}. "
               f"Result: {str(result)[:300]}")

    def _cancelled() -> None:
        _speak(f"Tell the user in one short sentence: Cancelled — {gate.title} "
               f"was not done.")

    return confirm.request(key=key, title=gate.title, detail=gate.detail,
                           run=execute, report=_report, on_cancel=_cancelled)
