"""Pak Abu reads a Grok Bot bot's reply and tells the user (plugins/app_prompt.py).

After a message is sent to a bot, a background watcher reads that chat in
Grok Bot (read only: no clicks, no keys) and waits for the bot's reply. When
the bot has gone quiet for a while, the reply goes on screen and Pak Abu says
the headline. The reply is someone else's text: it is wrapped as untrusted data
and Pak Abu is told not to call any tool for it.

    python tools/test_app_grok_reply.py
"""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:400]))
    if not ok: fails += 1

from plugins import app_prompt as A

BOT = "Kassim - Football Manager"

# ── reading the chat ─────────────────────────────────────────────────────────
pairs = [("You 5:58:28 PM", "You Bila nak update team aku?"),
         (f"{BOT} 5:58:40 PM", f"{BOT} Aku semak jadual sekarang."),
         (f"Message actions for {BOT} message at 5:58:40 PM", "Aku semak jadual sekarang."),
         ("Composer", "")]
check("parse_messages", A._grok_parse(pairs) == [
    ("You 5:58:28 PM", "You", "Bila nak update team aku?"),
    (f"{BOT} 5:58:40 PM", BOT, "Aku semak jadual sekarang.")], A._grok_parse(pairs))


# ── the watcher ──────────────────────────────────────────────────────────────
T = [0.0]
class Player:
    def __init__(self, can_say=True):
        self.said, self.shown, self.logs = [], [], []
        if can_say:
            self.request_say = lambda t: self.said.append((T[0], t))
    def show_content(self, title, text): self.shown.append((title, text))
    def write_log(self, t): self.logs.append(t)


def watch(script, player, before=("You 12:59:00 PM",), quiet=8, follow=180, limit=600):
    """script: [(from_time, messages)] - what the chat shows from that second on."""
    T[0] = 0.0
    def read():
        cur = None
        for start, msgs in script:
            if T[0] >= start:
                cur = msgs
        if isinstance(cur, Exception):
            raise cur
        return cur or []
    def sleep(s): T[0] += s
    A._watch_reply(BOT, set(before), player, read=read, sleep=sleep, clock=lambda: T[0],
                   quiet=quiet, follow=follow, limit=limit, every=1)
    return T[0]

old = [("You 12:59:00 PM", "You", "earlier")]
mine = ("You 1:00:00 PM", "You", "Bila?")
m1 = (f"{BOT} 1:00:10 PM", BOT, "Aku semak jadual sekarang.")
m2 = (f"{BOT} 1:00:50 PM", BOT, "GW16 deadline Sabtu 19:00. Team 1 dapat 55 mata.")
other = ("Mira Chief Of Staff 1:00:20 PM", "Mira Chief Of Staff", "Unrelated")
chat = old + [mine]
p = Player()
end = watch([(0, chat), (10, chat + [m1]), (20, chat + [m1, other]), (50, chat + [m1, other, m2])], p)
first = p.said[0] if p.said else (None, "")
check("first_reply_said_fast", first[0] is not None and 17 <= first[0] <= 20 and "Aku semak" in first[1]
      and "55 mata" not in first[1], first)
second = p.said[1] if len(p.said) > 1 else (None, "")
check("later_message_said_again", len(p.said) == 2 and "55 mata" in second[1] and "Aku semak" not in second[1],
      p.said)
check("stops_after_follow_time", 225 <= end <= 235, end)
said = " ".join(t for _w, t in p.said)
check("not_other_bots", "Unrelated" not in said and all("Unrelated" not in b for _t, b in p.shown), (said, p.shown))
check("reply_is_untrusted", "Do not call any tool" in first[1] and "untrusted" in first[1].lower(), first)
check("reply_on_screen", p.shown and BOT in p.shown[0][1] and "Aku semak" in p.shown[0][1], p.shown)

you2 = ("You 1:00:08 PM", "You", "Satu lagi")
m3 = (f"{BOT} 1:00:09 PM", BOT, "Jawapan soalan kedua.")
p = Player()
end = watch([(0, chat), (5, chat + [m1]), (7, chat + [m1, you2]), (8, chat + [m1, you2, m3])], p)
check("newer_message_hands_over", len(p.said) == 1 and "Aku semak" in p.said[0][1]
      and "kedua" not in p.said[0][1] and end < 30, (end, p.said))

p = Player()
end = watch([(0, chat)], p, limit=300)
check("no_reply_gives_up_at_limit", 300 <= end < 305, end)
check("no_reply_says_so", len(p.said) == 1 and "no reply" in p.said[0][1].lower() and not p.shown, p.said)

p = Player()
watch([(0, RuntimeError("window gone")), (30, chat + [m1])], p)
check("read_errors_never_raise", p.said and "Aku semak" in p.said[0][1], p.said)

p = Player()
watch([(0, [m1] + chat)], p, before=("You 12:59:00 PM", m1[0]), limit=60)
check("old_bot_messages_ignored", len(p.said) == 1 and "no reply" in p.said[0][1].lower(), p.said)

p = Player(can_say=False)
try:
    watch([(0, chat), (10, chat + [m1])], p)
    check("player_without_voice_still_shows", p.shown and "Aku semak" in p.shown[0][1], p.shown)
except Exception as e:
    check("player_without_voice_still_shows", False, e)


# ── run() starts the watcher after a Grok Bot send, and only then ───────────
bots = [BOT, "Robo - Web Assistant"]
log, watched = [], []
A._chats = lambda app: list(bots)
A._open_chat = lambda app, title: log.append(("open", app, title))
A._type_in = lambda app, text, send: log.append(("type", app, text, send))
A._grok_keys = lambda: {"You 1:00:00 PM"}
A._start_watch = lambda title, before, player: watched.append((title, before, player))

pl = Player()
out = A.run({"app": "grok", "action": "open", "chat": "kassim", "prompt": "Bila?"}, player=pl)
check("watch_started_after_send", watched == [(BOT, {"You 1:00:00 PM"}, pl)], watched)
check("says_will_report", "tell you" in out.lower(), out)

watched.clear()
A.run({"app": "grok", "action": "open", "chat": "kassim", "prompt": "Bila?"}, player=None)
check("no_player_no_watch", watched == [], watched)

watched.clear()
A.run({"app": "grok", "action": "open", "chat": "kassim"}, player=pl)
check("open_only_no_watch", watched == [], watched)

watched.clear()
A._chats = lambda app: ["Story Writer chat"]
A.run({"app": "chatgpt", "action": "open", "chat": "story", "prompt": "go"}, player=pl)
check("chatgpt_no_watch", watched == [], watched)

src = (ROOT / "plugins" / "app_prompt.py").read_text(encoding="utf-8")
body = src[src.index("def _watch_reply"):src.index("def _start_watch")]
check("watcher_reads_only", not any(w in body for w in ("_keys(", "click", "invoke(", "_focus(", "_clip_set")), body[:200])

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
