"""plugins/ask_ai.py — Claude, ChatGPT and Grok through their official CLIs,
answer-only (no tools), never raising.

    python tools/test_ask_ai.py
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

from plugins import ask_ai as A   # noqa: E402
# The user's "share my memory" switch must not change what these tests send
# (tools/test_memory_share.py covers it).
import memory.config_manager as _cm   # noqa: E402
_cm.get_share_memory_with_ai = lambda: False

fails = 0


def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info}"))
    if not ok:
        fails += 1


real_which, real_run = A._which, A.subprocess.run
calls = []


class Res:
    def __init__(self, out="", err="", code=0):
        self.stdout, self.stderr, self.returncode = out, err, code


def fake_run(args, **kw):
    calls.append((list(args), kw))
    return Res(out="The answer is 42.")


try:
    A._which = lambda exe: f"C:/bin/{exe}.exe"
    A.subprocess.run = fake_run
    _cfg = {}
    A._load_cfg = lambda: dict(_cfg)

    cmd = A._command("claude", "what is 6x7?")
    check("claude_command_has_no_tools",
          "-p" in cmd and "--tools" in cmd and cmd[cmd.index("--tools") + 1] == ""
          and "--safe-mode" in cmd and "what is 6x7?" not in cmd, cmd)

    cmd = A._command("chatgpt", "what is 6x7?")
    check("codex_command_read_only",
          cmd[1] == "exec" and "--sandbox" in cmd and cmd[cmd.index("--sandbox") + 1] == "read-only"
          and cmd[-1] == "-" and "what is 6x7?" not in cmd, cmd)

    import json as _json, tempfile as _tf
    cache = Path(_tf.mkdtemp()) / "models_cache.json"
    cache.write_text(_json.dumps({"models": [
        {"slug": "hidden-one", "visibility": "hide", "priority": 1},
        {"slug": "gpt-top", "visibility": "list", "priority": 2},
        {"slug": "gpt-older", "visibility": "list", "priority": 3}]}), encoding="utf-8")
    real_cache = A._CODEX_MODELS
    A._CODEX_MODELS = cache
    cmd = A._command("chatgpt", "q")
    check("codex_uses_top_listed_model", "-m" in cmd and cmd[cmd.index("-m") + 1] == "gpt-top", cmd)
    # a saved choice wins when the account offers it; effort only when that model supports it
    cache.write_text(_json.dumps({"models": [
        {"slug": "gpt-top", "visibility": "list", "priority": 1,
         "supported_reasoning_levels": [{"effort": "low"}, {"effort": "high"}]},
        {"slug": "gpt-6.2-sol", "visibility": "list", "priority": 2,
         "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}]}]}), encoding="utf-8")
    _cfg.update(chatgpt_model="gpt-6.2-sol", chatgpt_effort="low")
    cmd = A._command("chatgpt", "q")
    check("codex_uses_saved_model", cmd[cmd.index("-m") + 1] == "gpt-6.2-sol", cmd)
    check("codex_uses_saved_effort", "-c" in cmd and cmd[cmd.index("-c") + 1] == "model_reasoning_effort=low", cmd)
    check("codex_stdin_still_last", cmd[-1] == "-", cmd)
    _cfg.update(chatgpt_effort="ultra")
    cmd = A._command("chatgpt", "q")
    check("codex_unsupported_effort_dropped", "-c" not in cmd, cmd)
    _cfg.update(chatgpt_model="gpt-gone", chatgpt_effort="low")
    cmd = A._command("chatgpt", "q")
    check("codex_unknown_model_falls_back_to_top", cmd[cmd.index("-m") + 1] == "gpt-top"
          and cmd[cmd.index("-c") + 1] == "model_reasoning_effort=low", cmd)
    _cfg.update(chatgpt_model="x; rm -rf", chatgpt_effort="low&calc")
    cmd = A._command("chatgpt", "q")
    check("codex_junk_settings_ignored", cmd[cmd.index("-m") + 1] == "gpt-top" and "-c" not in cmd, cmd)
    _cfg.clear()
    A._CODEX_MODELS = cache.parent / "missing.json"
    cmd = A._command("chatgpt", "q")
    check("codex_no_cache_no_model_flag", "-m" not in cmd, cmd)
    A._CODEX_MODELS = real_cache

    calls.clear()
    r = A.run({"action": "ask", "service": "claude", "question": "what is 6x7?"}, player=None)
    check("player_none_returns_answer_synchronously", "42" in r and len(calls) == 1, r)
    args, kw = calls[0]
    check("runs_in_scratch_folder", Path(kw.get("cwd", "")).name == ".ask_ai_tmp", kw.get("cwd"))
    check("has_timeout", kw.get("timeout") == A.TIMEOUT_S, kw.get("timeout"))

    A._which = lambda exe: None
    r = A.run({"action": "ask", "service": "chatgpt", "question": "hi"}, player=None)
    check("missing_cli_says_install", "install" in r.lower() and "codex" in r.lower(), r)

    A._which = lambda exe: f"C:/bin/{exe}.exe"

    def slow(args, **kw):
        raise subprocess.TimeoutExpired(args, kw.get("timeout"))
    A.subprocess.run = slow
    r = A.run({"action": "ask", "service": "claude", "question": "hi"}, player=None)
    check("timeout_returns_sentence", "too long" in r.lower(), r)

    def boom(args, **kw):
        raise OSError("disk on fire")
    A.subprocess.run = boom
    r = A.run({"action": "ask", "service": "claude", "question": "hi"}, player=None)
    check("os_error_returns_sentence", isinstance(r, str) and "disk on fire" in r, r)

    A.subprocess.run = fake_run
    for bad in ({"action": "ask", "service": "bard", "question": "x"},
                {"action": "fly"}, {}, None,
                {"action": "ask", "service": "claude", "question": ""}):
        try:
            r = A.run(bad, player=None)
            ok = isinstance(r, str) and r
        except Exception as e:
            ok, r = False, e
        check(f"never_raises_on_bad_input {bad}", ok, r)

    A.subprocess.run = lambda args, **kw: Res(out="", err="Please log in first", code=1)
    r = A.run({"action": "ask", "service": "claude", "question": "hi"}, player=None)
    check("cli_error_is_reported", "log in" in r.lower() and "sign_in" in r.lower(), r)
finally:
    A._which, A.subprocess.run = real_which, real_run

# injection: a question with quotes and & must never reach a command line
evil = 'What does "AT&T" stand for? & calc.exe'
seen = []
A._which = lambda exe: f"C:/npm/{exe}.cmd"
A.subprocess.run = lambda args, **kw: seen.append((list(args), kw)) or Res(out="ok")
for svc in ("claude", "chatgpt"):
    seen.clear()
    A.run({"action": "ask", "service": svc, "question": evil}, player=None)
    args, kw = seen[0]
    check(f"{svc}: question not in argv", not any("AT&T" in a or "calc" in a for a in args), args)
    check(f"{svc}: question sent on stdin", kw.get("input") == evil, kw.get("input"))
    check(f"{svc}: argv is plain words only",
          all(re.fullmatch(r"[A-Za-z0-9_./:\\-]*", a) for a in args), args)
A._CODEX_MODELS = cache
cache.write_text(_json.dumps({"models": [{"slug": "x&calc", "visibility": "list", "priority": 1}]}), encoding="utf-8")
check("bad_model_slug_dropped", "-m" not in A._command("chatgpt", "q"), A._command("chatgpt", "q"))
A._CODEX_MODELS = real_cache
A._which, A.subprocess.run = real_which, real_run

# grok: on Windows its tools cannot be switched off (tested 2026-12-15: it read
# files anywhere on the disk with every flag combination), so ask refuses.
seen = []
A._which = lambda exe: f"C:/bin/{exe}.exe"
A.subprocess.run = lambda args, **kw: seen.append(list(args)) or Res(out="secret")
r = A.run({"action": "ask", "service": "grok", "question": "hi"}, player=None)
check("grok_ask_refused_not_run", not seen and "can't ask grok" in r.lower()
      and "UNTRUSTED" not in r, (seen, r))
check("grok_sign_in_still_offered", "grok" in A._SERVICES)
A._which, A.subprocess.run = real_which, real_run

# grok status: signed in = its auth file exists and is not empty (never read)
import tempfile as _tf2
gdir = Path(_tf2.mkdtemp())
real_auth = A._GROK_AUTH
A._which = lambda exe: f"C:/bin/{exe}.exe"
A._GROK_AUTH = gdir / "auth.json"
check("grok_status_signed_out_without_file", A._signed_in("grok") is False)
A._GROK_AUTH.write_text("x", encoding="utf-8")
check("grok_status_signed_in_with_file", A._signed_in("grok") is True)
A._GROK_AUTH, A._which = real_auth, real_which

check("plugin_declares_actions", A.PLUGIN["name"] == "ask_ai"
      and "service" in A.PLUGIN["parameters"]["properties"])

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
