"""core/routines/desktop.py — routines as the desktop app runs them.

main.py builds a host from its own session (can the assistant speak, how long
has the user been quiet, how to put words in its mouth) and calls attach().
The first time, the built-in routines are created from what the app did before
Mark LVII, so nobody loses a morning briefing to an upgrade:

    opening      the startup briefing — on if the MORNING BRIEF switch was on
    check-in     the proactive check-in after 15 quiet minutes, at most every 20
    news-watch   the topic watch, every 30 minutes

They stay routines from then on: switch them off, move the briefing to 08:30,
change its news topic or the check-in's subjects, by voice or from the panel.
"""
from __future__ import annotations

import threading
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent.parent
_lock = threading.Lock()
_engine = None

# What the check-in may be about, in rotation. Data now rather than code: the
# three focuses the proactive engine always had, and the user can change them.
DEFAULT_FOCUSES = [
    "The user's active projects or goals, if any are stored: ask how something is going, "
    "or offer a relevant tip.",
    "The time of day and the user's wellbeing: a warm check-in, a reminder to take a break, "
    "or something timely.",
    "Something genuinely interesting or useful — a fact, a suggestion, or a question based on "
    "what you know about this person.",
]


def routines_path() -> Path:
    return _BASE / "memory" / "routines.json"


def seed_defaults(engine, brief_enabled: bool) -> None:
    """Create the built-in routines once, from the settings the app had."""
    if engine.seeded:
        return
    if engine.find_builtin("briefing") is None:
        engine.add(name="Opening briefing", kind="builtin", builtin="briefing",
                   trigger={"type": "startup"}, system=True, enabled=bool(brief_enabled),
                   options={"news": True, "news_topic": "top world news today", "extra": ""})
    if engine.find_builtin("checkin") is None:
        engine.add(name="Check-in", kind="builtin", builtin="checkin",
                   trigger={"type": "idle", "minutes": 15, "cooldown": 20}, system=True, quiet=True,
                   options={"focuses": list(DEFAULT_FOCUSES)})
    if engine.find_builtin("news_watch") is None:
        engine.add(name="News watch", kind="builtin", builtin="news_watch",
                   trigger={"type": "time", "rule": {"type": "interval", "minutes": 30,
                                                     "start": "00:00", "end": "23:59"}},
                   system=True, quiet=True)
    engine.mark_seeded()


# PAK ABU: the trader's day (core/trading_day). Weekdays; each can be moved,
# switched off or run now by voice like any routine. `any_time`: they show on
# screen and on the phone even while the voice is not connected.
TRADING_ROUTINES = (
    ("Gold news alert", "gold_news",
     {"type": "interval", "minutes": 5, "start": "00:00", "end": "23:59", "days": [1, 2, 3, 4, 5]},
     {"lead_minutes": 30}),
    ("Morning trading briefing", "morning_brief",
     {"type": "weekly", "time": "07:30", "days": [1, 2, 3, 4, 5]}, {"city": ""}),
    ("Trading report", "trading_report",
     {"type": "weekly", "time": "23:30", "days": [1, 2, 3, 4, 5]}, {}),
)


def ensure_trading_routines(engine) -> None:
    for name, builtin, rule, options in TRADING_ROUTINES:
        if engine.find_builtin(builtin) is None:
            engine.add(name=name, kind="builtin", builtin=builtin,
                       trigger={"type": "time", "rule": dict(rule)}, system=True, quiet=True,
                       options={**options, "any_time": True})


def attach(host, log=print):
    """Start the routine engine for this app. Returns it."""
    global _engine
    with _lock:
        if _engine is None:
            from core.routines.engine import RoutineEngine
            eng = RoutineEngine(routines_path(), host, log=log, autostart=False)
            try:
                from memory.config_manager import get_brief_enabled
                brief = get_brief_enabled()
            except Exception:
                brief = True
            seed_defaults(eng, brief)
            try:
                ensure_trading_routines(eng)
            except Exception as e:
                log(f"[Routines] trading routines not added: {e}")
            eng.start()
            _engine = eng
        else:
            _engine.host = host
        return _engine


def engine():
    return _engine


def set_builtin_enabled(name: str, enabled: bool) -> None:
    """The HUD's switch for a built-in routine (MORNING BRIEF) turned it on or off."""
    eng = _engine
    found = eng.find_builtin(name) if eng else None
    if found and bool(found["enabled"]) != bool(enabled):
        eng.update(found["id"], enabled=bool(enabled))


def mirror_brief_switch(enabled: bool) -> None:
    """The briefing was switched by voice: keep the HUD's MORNING BRIEF setting
    telling the same story, and the fallback path too if routines ever fail."""
    from memory.config_manager import save_brief_enabled
    save_brief_enabled(bool(enabled))


class CallbackHost:
    """A host made of plain callables — what main.py hands to attach()."""

    def __init__(self, ready, idle_seconds, say, prompt, builtin, log):
        self.ready, self.idle_seconds, self.say = ready, idle_seconds, say
        self.prompt, self.builtin, self.log = prompt, builtin, log

    def start_task(self, text, agent, minutes, deliver):
        from core.tasks import desktop as tasks
        tasks.ensure().start(text, agent=agent, minutes=minutes, deliver=deliver, origin="routine")
