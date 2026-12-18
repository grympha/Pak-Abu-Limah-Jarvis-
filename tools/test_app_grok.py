"""Pak Abu tells a Grok Bot bot to do something (plugins/app_prompt.py, app 'grok').

  * The bot is picked by name from Grok Bot's sidebar; two matches -> ask.
  * A message is SENT only after the on-screen CONFIRM: these bots act.
  * Grok Bot has no "new chat"; without a bot name Pak Abu asks which bot.

    python tools/test_app_grok.py

No real window, keyboard or clipboard.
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
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

from plugins import app_prompt as A
from core import policy

check("app_names", A._app("grok") == "grok" and A._app("Grok Bot") == "grok" and A._app("grokbot") == "grok")

# names as Grok Bot reports them: list item = name + last message; main bot button
check("grok_title_from_item", A._grok_title("Siti - Affiliate ManagerHere are some general names",
                                            ["Siti - Affiliate Manager"]) == "Siti - Affiliate Manager")
check("grok_title_needs_button", A._grok_title("Siti - Affiliate ManagerHere", []) is None)
check("grok_main_bot", A._grok_main("Lola Chief Of Staff, Main Bot") == "Lola Chief Of Staff"
      and A._grok_main("Share") is None)

bots = ["Lola Chief Of Staff", "Siti - Affiliate Manager", "Sarip - Validator", "Deraman - FPL Manager",
        "Obot - CMS Assistant", "Megat - QA & Device Validator", "UDP team"]
check("pick_bot_by_first_name", A._pick(bots, "obot")[0] == ["Obot - CMS Assistant"])
check("pick_bot_with_filler", A._pick(bots, "the deraman bot in grok")[0] == ["Deraman - FPL Manager"])
check("pick_validator_ambiguous", len(A._pick(bots, "validator")[0]) == 2)

log = []
A._chats = lambda app: list(bots)
A._open_chat = lambda app, title: log.append(("open", app, title))
A._type_in = lambda app, text, send: log.append(("type", app, text, send))
A._open_url = lambda url: log.append(("url", url))
def run(**p):
    log.clear(); return A.run(p)

out = run(app="grok", action="open", chat="obot", prompt="Make the Geo Zone PDF shorter")
check("grok_opens_and_sends", log == [("open", "grok", "Obot - CMS Assistant"),
                                     ("type", "grok", "Make the Geo Zone PDF shorter", True)], log)
check("grok_says_sent", "obot" in out.lower() and "sent" in out.lower(), out)

out = run(app="grok", prompt="hello")                       # no bot named
check("grok_new_asks_which_bot", log == [] and "which bot" in out.lower(), out)

# the bot is named inside the sentence, not passed as 'chat'
check("bot_in_text", A._bot_in_text("Deraman, tolong check team FPL aku", bots) == "Deraman - FPL Manager")
check("bot_in_text_two_named_none", A._bot_in_text("ask obot and deraman", bots) is None)
check("bot_in_text_none", A._bot_in_text("check my team", bots) is None)
out = run(app="grok", prompt="Deraman, tolong check team FPL aku")
check("grok_named_in_sentence_sends", log == [("open", "grok", "Deraman - FPL Manager"),
      ("type", "grok", "Deraman, tolong check team FPL aku", True)], log)
out = run(app="grok", prompt="tell obot and deraman to stop")
check("grok_two_named_asks", log == [] and "which bot" in out.lower(), out)
out = run(app="grok", action="open", chat="validator", prompt="stop")
check("grok_ambiguous_sends_nothing", log == [] and "Sarip" in out and "Megat" in out, out)
out = run(app="grok", action="list")
check("grok_list", "Obot - CMS Assistant" in out and "Grok Bot" in out and not log, out)

G = policy.classify
g = G("app_prompt", {"app": "grok", "action": "open", "chat": "obot", "prompt": "Make the PDF"})
check("grok_send_held", g is not None and "obot" in g.title.lower() and "Make the PDF" in g.detail, g)
check("grok_open_only_not_held", G("app_prompt", {"app": "grok", "action": "open", "chat": "obot"}) is None)
check("grok_list_not_held", G("app_prompt", {"app": "grok", "action": "list"}) is None)
check("grok_new_unnamed_not_held", G("app_prompt", {"app": "grok", "prompt": "x"}) is None)
g = G("app_prompt", {"app": "grok", "prompt": "tanya deraman untuk check FPL team aku"})
check("grok_new_named_held_with_bot", g is not None and "Deraman - FPL Manager" in g.title, g)

src = (ROOT / "plugins" / "app_prompt.py").read_text(encoding="utf-8")
check("never_clicks_new_bot_or_share", all(w not in src for w in ("'New Bot'", '"New Bot"', "'Share'", '"Share"')))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
