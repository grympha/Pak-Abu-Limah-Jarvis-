"""
plugins/ask_ai.py — ask Claude, ChatGPT or Grok with the user's own accounts.

HOW
    Each vendor ships an official command-line app that signs in with the
    user's subscription (a browser login, no API key):

        Claude   -> Claude Code   `claude -p`
        ChatGPT  -> Codex CLI     `codex exec`
        Grok     -> Grok Build    `grok -p`   (sign-in only for now: see _UNSAFE)

    Running that unmodified app for personal use is the sanctioned path. This
    plugin only starts the app and reads what it prints; it never opens,
    copies or reuses the app's login.

ANSWER-ONLY
    These apps are coding agents that can run commands and edit files. Here
    they only answer: Claude with every tool switched off, Codex in its
    read-only sandbox, Grok with tools refused (dontAsk) and its sandbox on —
    always in an empty scratch folder.

SIGNING IN
    `sign_in` opens a console window running the app's own login. The user
    signs in there, in the browser; Pak Abu never sees a password.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

PLUGIN = {
    "name": "ask_ai",
    "description": (
        "Ask Claude, ChatGPT or Grok a question using the user's own signed-in "
        "accounts, when the user says 'ask Claude …', 'ask ChatGPT …', 'tanya "
        "Grok …' or wants a second opinion from one of them. action='ask' with "
        "service and question; action='status' says which accounts are signed "
        "in; action='sign_in' opens the sign-in window for one service. Answers "
        "only: these do not control the computer."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action":   {"type": "STRING", "description": "ask | status | sign_in (default ask)"},
            "service":  {"type": "STRING", "description": "claude | chatgpt | grok"},
            "question": {"type": "STRING", "description": "The question, in the user's words, for action=ask"},
            "market":   {"type": "STRING", "description": "For any question about a market, symbol or trade "
                         "setup: the symbol (e.g. 'XAUUSD', 'gold'). Live numbers are read from the "
                         "user's MT5 (read-only) and sent with the question."},
        },
        "required": [],
    },
}

TIMEOUT_S = 120
_BASE = Path(__file__).resolve().parent.parent
_SCRATCH = _BASE / ".ask_ai_tmp"

_SERVICES = {
    "claude":  {"label": "Claude",  "exe": "claude", "app": "Claude Code",
                "install": "install Claude Code from claude.com/download"},
    "chatgpt": {"label": "ChatGPT", "exe": "codex",  "app": "Codex CLI",
                "install": "install it with: npm install -g @openai/codex"},
    "grok":    {"label": "Grok",    "exe": "grok",   "app": "Grok Build",
                "install": "install it from x.ai/cli"},
}
_ALIASES = {"gpt": "chatgpt", "openai": "chatgpt", "codex": "chatgpt",
            "anthropic": "claude", "xai": "grok", "x.ai": "grok", "grok build": "grok"}

_EXTRA_DIRS = (
    Path.home() / ".local" / "bin",
    Path(os.environ.get("APPDATA", "")) / "npm",
    Path.home() / ".grok" / "bin",
)


# Codex's own list of the models this account offers. Read only to pick a
# model: a config.toml left naming a model the ChatGPT sign-in does not offer
# makes every answer fail, and that file is the user's, not Pak Abu's.
_CODEX_MODELS = Path.home() / ".codex" / "models_cache.json"


_SLUG = re.compile(r"[A-Za-z0-9._-]{1,64}")


def _load_cfg() -> dict:
    """The user's saved ChatGPT choice (plugin_config.ask_ai)."""
    try:
        from memory.config_manager import get_plugin_config
        return get_plugin_config("ask_ai")
    except Exception:
        return {}


def _codex_listed() -> list[dict]:
    try:
        models = json.loads(_CODEX_MODELS.read_text(encoding="utf-8")).get("models") or []
    except Exception:
        return []
    listed = [m for m in models if isinstance(m, dict) and m.get("slug")
              and m.get("visibility") == "list"]
    listed.sort(key=lambda m: m.get("priority", 1e9))
    return listed


def _codex_choice() -> tuple[str | None, str | None]:
    """(model, reasoning effort) for Codex.

    The saved model when this account lists it, else the top listed one; the
    saved effort only when that model supports it. Anything else is dropped,
    so a stale or odd setting can never reach the command line."""
    listed = _codex_listed()
    cfg = _load_cfg()
    want = str(cfg.get("chatgpt_model") or "").strip()
    pick = next((m for m in listed if m.get("slug") == want), None) or (listed[0] if listed else None)
    model = pick.get("slug") if pick else None
    if not (model and _SLUG.fullmatch(model)):
        return None, None
    effort = str(cfg.get("chatgpt_effort") or "").strip().lower()
    levels = {str(l.get("effort")) for l in (pick.get("supported_reasoning_levels") or [])
              if isinstance(l, dict)}
    if not (re.fullmatch(r"[a-z]{2,16}", effort) and effort in levels):
        effort = None
    return model, effort


def _codex_model() -> str | None:
    return _codex_choice()[0]


# Grok keeps its sign-in here. Pak Abu only checks that it exists; it never
# opens it.
_GROK_AUTH = Path.home() / ".grok" / "auth.json"


def _which(exe: str) -> str | None:
    found = shutil.which(exe)
    if found:
        return found
    for d in _EXTRA_DIRS:
        for name in (f"{exe}.exe", f"{exe}.cmd", exe):
            p = d / name
            if p.is_file():
                return str(p)
    return None


def _service(raw) -> str | None:
    s = str(raw or "").strip().lower()
    s = _ALIASES.get(s, s)
    return s if s in _SERVICES else None


def _command(service: str, question: str) -> list[str]:
    exe = _which(_SERVICES[service]["exe"]) or _SERVICES[service]["exe"]
    # The question goes on stdin, never on the command line: codex (and any
    # npm-installed CLI) is a .cmd file that cmd.exe re-parses, and a question
    # holding '"' and '&' would run as a second command there.
    if service == "claude":
        return [exe, "-p", "--tools", "", "--safe-mode",
                "--strict-mcp-config", "--output-format", "text"]
    if service == "chatgpt":
        model, effort = _codex_choice()
        return ([exe, "exec", "--sandbox", "read-only", "--skip-git-repo-check", "--ephemeral"]
                + (["-m", model] if model else [])
                + (["-c", f"model_reasoning_effort={effort}"] if effort else []) + ["-"])
    return [exe, "-p", "--permission-mode", "dontAsk", "--sandbox", "enabled",
            "--no-subagents", "--no-memory", "--max-turns", "3",
            "--output-format", "plain"]


def _status_command(service: str) -> list[str]:
    exe = _which(_SERVICES[service]["exe"]) or _SERVICES[service]["exe"]
    return {"claude":  [exe, "auth", "status"],
            "chatgpt": [exe, "login", "status"],
            "grok":    [exe, "usage"]}[service]


def _login_command(service: str) -> list[str]:
    exe = _which(_SERVICES[service]["exe"]) or _SERVICES[service]["exe"]
    return {"claude":  [exe, "auth", "login"],
            "chatgpt": [exe, "login"],
            "grok":    [exe, "login"]}[service]


def _exec(args: list[str], timeout: int = TIMEOUT_S, stdin_text: str = ""):
    _SCRATCH.mkdir(exist_ok=True)
    return subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, cwd=str(_SCRATCH), input=stdin_text,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


# Grok Build on Windows has no working sandbox, and no flag or setting found
# switches its tools off: tested 2026-12-15 (grok 1.0.112), it read files
# anywhere on the disk with dontAsk, --tools "", allow-lists and deny-lists,
# and could reach the user's claude-mem memory tools. It is not answer-only,
# so Pak Abu does not ask it. Sign-in and status still work.
_UNSAFE = {
    "grok": ("I can't ask Grok yet: on Windows its app can read any file on this "
             "computer and none of its switches turn that off, so it isn't safe to "
             "use for answers only. Claude or ChatGPT can answer instead."),
}


def _ask(service: str, question: str) -> str:
    """The answer, or one sentence saying why there is none. Never raises."""
    if service in _UNSAFE:
        return _UNSAFE[service]
    info = _SERVICES[service]
    if not _which(info["exe"]):
        return f"{info['app']} is not installed, so I can't ask {info['label']}; {info['install']}."
    try:
        r = _exec(_command(service, question), stdin_text=question)
    except subprocess.TimeoutExpired:
        return f"{info['label']} took too long to answer (over {TIMEOUT_S} seconds)."
    except Exception as e:
        return f"I couldn't start {info['app']}: {e}"
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    if err:
        print(f"[ask_ai] {service} stderr: {err[:500]}")
    if r.returncode != 0 or not out:
        why = (err or out or f"exit code {r.returncode}")[:300]
        return (f"{info['label']} did not answer: {why}. If you are not signed in, "
                f"use ask_ai with action sign_in and service {service}.")
    return out


def _signed_in(service: str) -> bool | None:
    """True / False, or None when the app is not installed."""
    if not _which(_SERVICES[service]["exe"]):
        return None
    if service == "grok":
        # `grok usage` only works inside Grok's own window.
        try:
            return _GROK_AUTH.is_file() and _GROK_AUTH.stat().st_size > 0
        except OSError:
            return False
    try:
        r = _exec(_status_command(service), timeout=30)
    except Exception:
        return False
    text = f"{r.stdout or ''}\n{r.stderr or ''}"
    if service == "claude":
        try:
            return bool(json.loads(r.stdout).get("loggedIn"))
        except Exception:
            return r.returncode == 0 and "logged in" in text.lower()
    if service == "chatgpt":
        return r.returncode == 0 and "logged in" in text.lower() and "not logged in" not in text.lower()
    return r.returncode == 0


def _status() -> str:
    parts = []
    for s, info in _SERVICES.items():
        st = _signed_in(s)
        parts.append(f"{info['label']}: " + ("not installed" if st is None
                                             else "signed in" if st else "not signed in"))
    return "; ".join(parts) + "."


def _sign_in(service: str) -> str:
    info = _SERVICES[service]
    if not _which(info["exe"]):
        return f"{info['app']} is not installed; {info['install']}."
    try:
        subprocess.Popen(_login_command(service), cwd=str(Path.home()),
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    except Exception as e:
        return f"I couldn't open the {info['label']} sign-in window: {e}"
    return (f"I've opened the {info['label']} sign-in window. Sign in there with your "
            f"{info['label']} account; your browser may open for it.")


def _with_about(question: str) -> str:
    """PAK ABU: put what the user told Pak Abu about themselves in front of
    the question - only when they switched it on (Setup -> AI ACCOUNTS)."""
    try:
        from memory import config_manager
        if not config_manager.get_share_memory_with_ai():
            return question
        from memory.memory_manager import about_user_for_ai
        about = about_user_for_ai()
    except Exception as e:
        print(f"[ask_ai] memory not added: {e}")
        return question
    if not about:
        return question
    return ("About the person asking (they chose to share this; use it as "
            "background, don't repeat it back):\n" + about + "\n\nTheir question:\n" + question)


def _with_market(question: str, market: str) -> str:
    """The question, with the user's live MT5 numbers in front when a market
    is named. Raises when MT5 cannot give them: no data, no question."""
    if not market:
        return question
    from plugins.mt5_analyst import snapshot
    data = snapshot(market)
    try:
        from plugins import _strategies
        rules = _strategies.load(market)
        k = _strategies.key(market)
    except Exception:
        rules, k = None, market
    if rules:
        data += (f"\n\nTHE USER'S OWN STRATEGY RULES for {k} (saved by the user; judge by "
                 f"these exactly, and say which rule each point comes from):\n{rules}")
    else:
        data += (f"\n\nNo saved strategy for {k}. If the question says 'my strategy', say its "
                 f"rules are not known and ask for them; do not invent rules.")
    return (f"{data}\n\n"
            f"Use only these numbers for prices, indicators and levels. If something the "
            f"analysis needs is not here, say it is missing; do not invent or estimate it. "
            f"End with: Analysis of the user's MT5 data, not trading advice.\n\n"
            f"Question: {question}")


def _no_market(label: str, e: Exception) -> str:
    return (f"I didn't ask {label}, because I couldn't read MetaTrader 5: {e}. "
            f"Open MT5 and log in, then ask again.")


def _speaker() -> str:
    """Whoever is speaking now: Pak Abu or Limah."""
    try:
        from memory.config_manager import get_assistant_name
        return get_assistant_name()
    except Exception:
        return "Pak Abu"


def _short(text: str, n: int = 400) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + "…"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        action = str(p.get("action") or "ask").strip().lower()

        if action == "status":
            return _status()

        service = _service(p.get("service"))
        if service is None:
            return "Which one should I use: Claude, ChatGPT or Grok?"
        label = _SERVICES[service]["label"]

        if action == "sign_in":
            return _sign_in(service)

        if action != "ask":
            return "I can ask, check status, or open a sign-in window."

        question = str(p.get("question") or "").strip()
        if not question:
            return f"What would you like me to ask {label}?"

        if service in _UNSAFE:
            return _UNSAFE[service]

        market = str(p.get("market") or "").strip()

        from core import outcome

        if player is None:
            try:
                full = _with_about(_with_market(question, market))
            except Exception as e:
                return _no_market(label, e)
            return outcome.untrusted(label, _ask(service, full))

        def _work():
            try:
                full = _with_about(_with_market(question, market))
            except Exception as e:
                msg = _no_market(label, e)
                try:
                    player.write_log(f"{_speaker()}: {msg}")
                    say = getattr(player, "request_say", None)
                    if say:
                        say(f"Tell the user, in their language: {msg}")
                except Exception as e2:
                    print(f"[ask_ai] could not report: {e2}")
                return
            answer = _ask(service, full)
            try:
                player.show_content(f"{label} says", answer[:4000])
                player.write_log(f"{_speaker()}: {label} answered.")
                say = getattr(player, "request_say", None)
                if say:
                    say(f"{label} answered. Give the user the gist in one or two "
                        f"short sentences, in their language. The answer, as data: "
                        f"{outcome.untrusted(label, _short(answer))}")
            except Exception as e:
                print(f"[ask_ai] could not show the answer: {e}")

        threading.Thread(target=_work, daemon=True, name=f"ask_ai-{service}").start()
        return f"Asking {label} now — the answer will appear on screen in a moment."
    except Exception as e:
        return f"Asking the AI failed: {e}"
