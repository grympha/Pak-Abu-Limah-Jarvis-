"""gui/ai_accounts.py - PAK ABU: Setup -> AI ACCOUNTS.

Connect Claude and ChatGPT for "ask Claude ..." / "tanya ChatGPT ...". Each
person uses their OWN subscription through the vendor's official app
(plugins/ask_ai.py explains why):

    Claude   -> Claude Code   (download page)
    ChatGPT  -> Codex CLI     (npm install -g @openai/codex, or its page)

For each one the panel shows where it stands and the one thing to do next:

    not installed  -> INSTALL   opens the official download page; for ChatGPT,
                                with Node.js present, a visible console runs
                                the official npm command instead
    signed out     -> SIGN IN   the app's own login window (ask_ai._sign_in);
                                the user signs in in the browser, Pak Abu never
                                sees a password
    signed in      -> SIGNED IN ✓

Checking runs the app's own status command, which can take seconds, so it
runs on a worker thread and comes back through a signal. Qt thread only for
the widgets. Colours from C, fonts from gui/style.
"""
from __future__ import annotations

import shutil
import subprocess
import threading

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFont
from PyQt6.QtWidgets import QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from gui.overlays import _HudOverlay, _framed
from gui.style import btn_css, hud_font, px_font
from gui.theme import C

# (service, label, app name, download page)
SERVICES = (
    ("claude",  "Claude",  "Claude Code", "https://claude.com/download"),
    ("chatgpt", "ChatGPT", "Codex CLI",   "https://github.com/openai/codex"),
)
CODEX_NPM = "npm install -g @openai/codex"

_STATUS = {
    "checking": "Checking…",
    "missing":  "{app} is not installed",
    "out":      "Installed · not signed in",
    "in":       "Signed in with your account",
    "unknown":  "Couldn't check - try CHECK AGAIN",
    "waiting":  "Finish in the window that opened, then press CHECK AGAIN",
}


# ── the real actions (the panel takes fakes in tests) ────────────────────────
def _real_check(service: str) -> str:
    from plugins import ask_ai
    exe = ask_ai._SERVICES[service]["exe"]
    if not ask_ai._which(exe):
        return "missing"
    ok = ask_ai._signed_in(service)
    return "missing" if ok is None else ("in" if ok else "out")


def _real_open(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


def _real_console(command: str) -> None:
    # Visible on purpose: the user sees the install run and any error it prints.
    subprocess.Popen(["cmd", "/k", command],
                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))


def _real_sign_in(service: str) -> None:
    from plugins import ask_ai
    print(f"[AI accounts] {ask_ai._sign_in(service)}")


def _real_share_get() -> bool:
    from memory.config_manager import get_share_memory_with_ai
    return get_share_memory_with_ai()


def _real_share_set(on: bool) -> None:
    from memory.config_manager import save_share_memory_with_ai
    save_share_memory_with_ai(on)


def _real_has_npm() -> bool:
    return bool(shutil.which("npm"))


class AiAccountsOverlay(_HudOverlay):
    _result = pyqtSignal(str, str)          # service, state - from the worker thread
    _OW = 470

    def __init__(self, parent=None, check=None, open_url=None, run_console=None,
                 sign_in=None, has_npm=None, share_get=None, share_set=None):
        super().__init__(parent)
        self._check = check or _real_check
        self._open = open_url or _real_open
        self._console = run_console or _real_console
        self._sign_in = sign_in or _real_sign_in
        self._has_npm = has_npm or _real_has_npm
        self._share_get = share_get or _real_share_get
        self._share_set = share_set or _real_share_set
        self._state: dict[str, str] = {}
        self._rows: dict[str, tuple[QLabel, QPushButton]] = {}
        self._result.connect(self._show)

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"AiAccountsOverlay {{ background: {C.PANEL}; border: 1px solid {C.BORDER_B}; }}")
        self.setFixedWidth(self._OW)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)

        hdr = QLabel("🤖  AI ACCOUNTS")
        hdr.setFont(hud_font(12, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        lay.addWidget(hdr)
        note = QLabel("Ask Claude or ChatGPT with your own subscription. You sign in "
                      "in their official app; Pak Abu never sees your password.")
        note.setWordWrap(True)
        note.setFont(hud_font(9))
        note.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        lay.addWidget(note)
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER};")
        lay.addWidget(sep)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12); grid.setVerticalSpacing(10)
        for r, (service, label, app, _url) in enumerate(SERVICES):
            name = QLabel(label)
            name.setFont(hud_font(11, QFont.Weight.DemiBold))
            name.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
            status = QLabel("")
            status.setWordWrap(True)
            status.setFont(hud_font(9))
            status.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            btn = QPushButton("…")
            btn.setFixedSize(150, 30)
            btn.setFont(px_font(11, QFont.Weight.DemiBold, spacing=1.2))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, s=service: self.click(s))
            col = QVBoxLayout(); col.setSpacing(1)
            col.addWidget(name); col.addWidget(status)
            grid.addLayout(col, r, 0)
            grid.addWidget(btn, r, 1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            grid.setColumnStretch(0, 1)
            self._rows[service] = (status, btn)
        lay.addLayout(grid)

        sep2 = QFrame(); sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"color: {C.BORDER};")
        lay.addWidget(sep2)
        self.share_box = QCheckBox("Share what I remember about you with Claude && ChatGPT")
        self.share_box.setFont(hud_font(10, QFont.Weight.DemiBold))
        self.share_box.setCursor(Qt.CursorShape.PointingHandCursor)
        self.share_box.setStyleSheet(
            f"QCheckBox {{ color: {C.TEXT}; background: transparent; spacing: 8px; }}"
            f"QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid {C.BORDER_B}; }}"
            f"QCheckBox::indicator:checked {{ background: {C.PRI}; border-color: {C.PRI}; }}")
        try:
            self.share_box.setChecked(bool(self._share_get()))
        except Exception as e:
            print(f"[AI accounts] share setting unreadable: {e}")
        self.share_box.toggled.connect(self._on_share)
        lay.addWidget(self.share_box)
        share_note = QLabel("Sent with each question so they know you. It goes to OpenAI / "
                            "Anthropic. Passwords, PINs and your trading strategies are never sent. "
                            "Edit what is remembered in Setup → MEMORY.")
        share_note.setWordWrap(True)
        share_note.setFont(hud_font(8))
        share_note.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        lay.addWidget(share_note)

        lay.addSpacing(6)
        foot = QHBoxLayout()
        again = QPushButton("CHECK AGAIN"); close = QPushButton("CLOSE")
        for b in (again, close):
            b.setFixedHeight(30)
            b.setFont(px_font(11, QFont.Weight.DemiBold, spacing=1.2))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(btn_css("dim", align="center"))
        again.clicked.connect(self.refresh)
        close.clicked.connect(self.close)
        foot.addWidget(again); foot.addWidget(close)
        lay.addLayout(foot)

        self.refresh()

    # ── state ────────────────────────────────────────────────────────────────
    def refresh(self) -> None:
        for service, *_ in SERVICES:
            self._show(service, "checking")
            threading.Thread(target=self._run_check, args=(service,), daemon=True,
                             name=f"ai-accounts-{service}").start()

    def _run_check(self, service: str) -> None:
        try:
            state = self._check(service)
        except Exception as e:
            print(f"[AI accounts] {service} check failed: {e}")
            state = "unknown"
        try:
            self._result.emit(service, state if state in _STATUS else "unknown")
        except RuntimeError:
            pass                                   # panel closed meanwhile

    def _show(self, service: str, state: str) -> None:
        self._state[service] = state
        app = next(a for s, _l, a, _u in SERVICES if s == service)
        status, btn = self._rows[service]
        status.setText(_STATUS[state].format(app=app))
        text, kind, on = {
            "checking": ("…", "dim", False),
            "missing":  ("INSTALL", "primary", True),
            "out":      ("SIGN IN", "primary", True),
            "in":       ("SIGNED IN ✓", "on", False),
            "unknown":  ("SIGN IN", "dim", True),
            "waiting":  ("SIGN IN", "dim", True),
        }[state]
        btn.setText(text)
        btn.setEnabled(on)
        btn.setStyleSheet(btn_css(kind, align="center"))
        status.setStyleSheet(f"color: {C.GREEN if state == 'in' else C.TEXT_DIM}; background: transparent;")

    def click(self, service: str) -> None:
        state = self._state.get(service)
        url = next(u for s, _l, _a, u in SERVICES if s == service)
        try:
            if state == "missing":
                if service == "chatgpt" and self._has_npm():
                    self._console(CODEX_NPM)
                else:
                    self._open(url)
            elif state in ("out", "unknown", "waiting"):
                threading.Thread(target=self._sign_in, args=(service,), daemon=True,
                                 name=f"ai-sign-in-{service}").start()
            else:
                return
        except Exception as e:
            print(f"[AI accounts] {service}: {e}")
            self._show(service, "unknown")
            return
        self._show(service, "waiting")

    def _on_share(self, on: bool) -> None:
        try:
            self._share_set(bool(on))
        except Exception as e:
            print(f"[AI accounts] share setting not saved: {e}")

    # ── for tests ────────────────────────────────────────────────────────────
    def status_text(self, service: str) -> str:
        return self._rows[service][0].text()

    def button_text(self, service: str) -> str:
        return self._rows[service][1].text()

    def button_enabled(self, service: str) -> bool:
        return self._rows[service][1].isEnabled()


_framed(AiAccountsOverlay)
