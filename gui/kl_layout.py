"""gui/kl_layout.py — what sits over the KL city screen.

KLHello    who Limah is, the greeting, today's date and the time (top left).
KLToday    a glass card with today's facts: next prayer, email, weather, gold,
           the drive home. A fact that could not be had says so; none is made up.
KLChips    quick things to ask, as pills above the ask bar.
KLOverlay  keeps all of these, the chat and the ask bar in place over the
           scene when the window is resized.

Built and changed on the Qt thread only. Colours from C, fonts from gui/style.
"""
from __future__ import annotations

import datetime as dt

from PyQt6.QtCore import QRect, QEvent, QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QWidget

from gui.rumah import GlassCard, _label, date_text, greeting, tr
from gui.style import px_font
from gui.theme import C


def clock_text(d: dt.datetime) -> str:
    return f"{(d.hour % 12) or 12}:{d.minute:02d} {'AM' if d.hour < 12 else 'PM'}"


def hhmm_12(hhmm: str) -> str:
    """'16:36' -> '4:36 PM' (as Malaysians read prayer times)."""
    try:
        h, m = (int(x) for x in str(hhmm).split(":")[:2])
    except ValueError:
        return str(hhmm)
    return clock_text(dt.datetime(2000, 1, 1, h % 24, m))


def role_text(ai_name: str, user_name: str) -> str:
    user = (user_name or "").strip()
    return tr("kl.role", name=ai_name, user=user) if user else tr("kl.role_plain", name=ai_name)


class KLHello(QWidget):
    """Painted, so it can carry a soft shadow over a bright sky. It sits on the
    moving city, so it is repainted every frame: the text is drawn once into a
    picture and that is reused until the words, size or colours change."""

    def __init__(self, ai_name: str, user_name: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._ai, self._user = ai_name, user_name
        self.setFixedHeight(112)
        self._pix: QPixmap | None = None
        self._pix_key = None
        self.builds = 0                     # how many times the picture was drawn (tests)

    def set_names(self, ai_name: str, user_name: str | None = None) -> None:
        self._ai = ai_name
        if user_name is not None:
            self._user = user_name
        self.update()

    def lines(self, now: dt.datetime | None = None) -> tuple[str, str, str]:
        now = now or dt.datetime.now()
        hello = greeting(now.hour, self._user).rstrip(".")
        return role_text(self._ai, self._user), hello, f"{date_text(now)} · {clock_text(now)}"

    def tick(self) -> None:
        self.update()

    def retranslate(self) -> None:
        self.update()

    def text_width(self) -> int:
        """how wide the widest line is drawn, for keeping the city's names clear of it"""
        role, hello, when = self.lines()
        size = 42
        while size > 24 and QFontMetrics(px_font(size, QFont.Weight.Light)).horizontalAdvance(hello) > self.width() - 8:
            size -= 2
        return max(QFontMetrics(px_font(size, QFont.Weight.Light)).horizontalAdvance(hello),
                   QFontMetrics(px_font(15, QFont.Weight.DemiBold)).horizontalAdvance(role) + 20,
                   QFontMetrics(px_font(17)).horizontalAdvance(when))

    def paintEvent(self, _):
        role, hello, when = self.lines()
        dpr = self.devicePixelRatioF() or 1.0
        key = (role, hello, when, self.width(), self.height(), round(dpr, 3), C.AMB, C.GREEN, C.TEXT)
        if key != self._pix_key or self._pix is None:
            img = QImage(max(1, round(self.width() * dpr)), max(1, round(self.height() * dpr)),
                         QImage.Format.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(0)
            q = QPainter(img)
            self.paint_text(q, (role, hello, when))
            self._pix = QPixmap.fromImage(img)
            self._pix_key = key
            self.builds += 1
        p = QPainter(self)
        if not p.isActive():
            return
        p.drawPixmap(0, 0, self._pix)
        p.end()

    def paint_text(self, p: QPainter, lines=None) -> None:
        """Draw the three lines (and Limah's mark) with p, then end it."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        role, hello, when = lines or self.lines()
        # the songket diamond that is Limah's mark everywhere on this screen
        p.save()
        p.translate(7, 14)
        p.rotate(45)
        p.fillRect(QRectF(-4.5, -4.5, 9, 9), QColor(C.AMB))
        p.restore()

        def shadowed(text, font, colour, x, y):
            p.setFont(font)
            p.setPen(QColor(0, 0, 0, 110))
            p.drawText(QPointF(x + 1, y + 2), text)
            p.setPen(colour)
            p.drawText(QPointF(x, y), text)

        shadowed(role, px_font(15, QFont.Weight.DemiBold), QColor(C.GREEN), 20, 19)
        size = 42
        while size > 24 and QFontMetrics(px_font(size, QFont.Weight.Light)).horizontalAdvance(hello) > self.width() - 8:
            size -= 2
        shadowed(hello, px_font(size, QFont.Weight.Light), QColor("#ffffff"), 0, 66)
        shadowed(when, px_font(17), QColor(C.TEXT), 1, 96)
        p.end()


class KLToday(GlassCard):
    ROWS = (("prayer", "AMB"), ("email", "GREEN"), ("weather", "ACC2"), ("gold", "AMB"), ("traffic", "RED"))

    def __init__(self, parent=None):
        super().__init__("kl.today", parent)
        self._facts: dict = {}
        self._rows = {}
        for key, colour in self.ROWS:
            row = QHBoxLayout()
            row.setSpacing(9)
            dot = QLabel()
            dot.setFixedSize(8, 8)
            dot.setStyleSheet(f"background: {getattr(C, colour)}; border-radius: 4px;")
            name = _label("", 15, colour="TEXT")
            value = _label("", 13, colour="TEXT_DIM")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(name, 1)
            row.addWidget(value)
            self.body.addLayout(row)
            self._rows[key] = (name, value)
        self.body.addStretch()
        self.set_facts({})

    def rows(self) -> dict[str, tuple[str, str]]:
        """{key: (name, value)} as shown, for tests."""
        return {k: (n.text(), v.text()) for k, (n, v) in self._rows.items()}

    def set_facts(self, facts: dict) -> None:
        self._facts = dict(facts or {})
        f, waiting = self._facts, not self._facts
        unknown = tr("kl.row.waiting") if waiting else "—"
        pr = f.get("prayer")
        self._show("prayer", pr[0] if pr else tr("kl.tag.solat"), hhmm_12(pr[1]) if pr else unknown)
        n = f.get("email")
        self._show("email", tr("kl.row.email"),
                   unknown if n is None else tr("kl.row.unread", n=n) if n else tr("kl.row.none"))
        w = f.get("weather")
        if w:
            val = tr("kl.row.rain", t=w["temp"], p=w["rain"]) if w.get("rain") is not None else tr("kl.row.temp", t=w["temp"])
        else:
            val = unknown
        self._show("weather", tr("kl.row.weather"), val)
        self._show("gold", tr("kl.row.gold") + " XAUUSD", f.get("gold") or unknown)
        self._show("traffic", tr("kl.row.traffic"), tr("kl.row.ask"))

    def _show(self, key: str, name: str, value: str) -> None:
        a, b = self._rows[key]
        a.setText(name)
        b.setText(value)

    def retranslate(self) -> None:
        self.retranslate_title()
        self.set_facts(self._facts)


CHIP_KEYS = ("kl.chip.day", "kl.chip.email", "kl.chip.prayer", "kl.chip.traffic", "kl.chip.news")


class KLChips(QWidget):
    """Pills that ask Limah a question as if it were typed."""
    asked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        lay.addStretch()
        self._buttons = []
        for key in CHIP_KEYS:
            b = QPushButton()
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFont(px_font(14))
            b.clicked.connect(lambda _=False, btn=b: self.asked.emit(btn.text()))
            lay.addWidget(b)
            self._buttons.append((key, b))
        lay.addStretch()
        self.retranslate()

    def texts(self) -> list[str]:
        return [b.text() for _k, b in self._buttons]

    def fit(self, width: int) -> None:
        """Show the first chips that fit in width; the rest wait for a wider window."""
        used = 0
        for _k, b in self._buttons:
            need = b.sizeHint().width() + 8
            b.setVisible(used + need <= width)
            used += need if b.isVisible() else 0

    def retranslate(self) -> None:
        for key, b in self._buttons:
            b.setText(tr(key))
            b.setStyleSheet(
                f"QPushButton {{ color: {C.TEXT}; background: rgba(4,26,32,0.66); border: 1px solid {C.GREEN};"
                f" border-radius: 15px; padding: 5px 13px; }}"
                f"QPushButton:hover {{ border-color: {C.PRI}; color: {C.WHITE}; }}"
                f"QPushButton:focus {{ border: 2px solid {C.PRI}; }}")


DOCK_KEYS = ("setup", "controls", "look", "plugins", "memory", "screen")


class KLDock(QWidget):
    """Setup, controls, look, plugins, memory, full screen — small, two by three."""

    def __init__(self, actions: dict, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        self._buttons = []
        for i, key in enumerate(DOCK_KEYS):
            b = QPushButton()
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFont(px_font(12, QFont.Weight.DemiBold, spacing=1.2))
            b.setFixedHeight(28)
            if key in actions:
                b.clicked.connect(lambda _=False, fn=actions[key]: fn())
            grid.addWidget(b, i // 2, i % 2)
            self._buttons.append((key, b))
        self.retranslate()

    def retranslate(self) -> None:
        for key, b in self._buttons:
            b.setText(tr(f"rumah.dock.{key}"))
            b.setStyleSheet(
                f"QPushButton {{ color: {C.TEXT}; background: rgba(4,26,32,0.9); border: 1px solid {C.BORDER_B};"
                f" border-radius: 4px; padding: 2px 8px; }}"
                f"QPushButton:hover {{ border-color: {C.PRI}; color: {C.WHITE}; }}"
                f"QPushButton:focus {{ border: 2px solid {C.PRI}; }}")


class KLOverlay(QObject):
    """Places the pieces over the scene on every resize, the way the mockup lays them out."""

    def __init__(self, scene: QWidget, *, hello, today, chat, chips, ask, stairs=None, wave_from_bottom=None, lang=None):
        super().__init__(scene)
        self.lang = lang
        self.scene, self.hello, self.today, self.chat = scene, hello, today, chat
        self.chips, self.ask, self.stairs, self._wave = chips, ask, stairs, wave_from_bottom
        for w in (today, chat):
            w.fill_alpha = 0.9              # solid enough that the city doesn't read through
            w.kl_glass = True
        for w in (hello, today, chat, chips, ask, stairs, lang):
            if w is not None:
                w.setParent(scene)
                w.show()
                w.raise_()
        scene.installEventFilter(self)
        self.place()

    def eventFilter(self, obj, ev):
        if obj is self.scene and ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.place()
        return False

    def _hello_box(self):
        """only the part of the greeting that has text in it"""
        g = self.hello.geometry()
        w = getattr(self.hello, "text_width", lambda: g.width())()
        return QRect(g.x(), g.y(), min(g.width(), w + 16), g.height())

    def place(self) -> None:
        W, H = self.scene.width(), self.scene.height()
        if W < 50 or H < 50:
            return
        cw = int(min(380, max(260, W * .28)))
        self.chat.setGeometry(W - cw - 22, 22, cw, max(200, H - 300))
        self.hello.setGeometry(26, 18, max(200, W - cw - 70), 112)
        tw = int(min(290, max(220, W * .24)))
        ah = max(56, self.ask.sizeHint().height())
        ch = 34
        band = H - ah - 16 - ch - 10                    # top of the chips row
        # The left column (Today, the buttons, EN/BM) runs down from the top and
        # the chips + ask bar up from the bottom. In a short city (the news panel
        # open below it) they met: the buttons covered the chips and the ask bar.
        # Then the bottom row moves right of the column, and if the column still
        # does not fit, the Today card gives up height.
        th = 196
        sh = self.stairs.sizeHint().height() if self.stairs is not None else 0
        ls = self.lang.sizeHint() if self.lang is not None else None
        col = th + (12 + sh if self.stairs is not None else 0) + (10 + ls.height() if ls is not None else 0)
        left = 20
        if 140 + col > band - 8:
            left = 22 + tw + 16
            th = max(120, th - max(0, 140 + col - (H - 12)))
        self.today.setGeometry(22, 140, tw, th)
        if self.stairs is not None:
            self.stairs.setGeometry(22, 140 + th + 12, tw, sh)
        if self.lang is not None:                       # EN | BM under the settings buttons
            y = (self.stairs.geometry().bottom() + 10) if self.stairs is not None else 140 + th + 12
            self.lang.setGeometry(22, y, ls.width(), ls.height())
        aw = int(min(640, max(300, W - left - 40)))
        ax = max(left, (W - aw) // 2)
        aw = min(aw, W - ax - 20)
        self.ask.setGeometry(ax, H - ah - 16, aw, ah)
        self.chips.setGeometry(left, H - ah - 16 - ch - 10, W - left - 20, ch)
        self.chips.fit(W - left - 20)
        if hasattr(self.scene, "set_solid"):          # the city repaints round these, not under them
            self.scene.set_solid([w.geometry() for w in (self.today, self.chat) if w is not None and w.isVisible()])
        if hasattr(self.scene, "set_avoid"):          # names and tags stay out from under cards
            self.scene.set_avoid([w.geometry() for w in (self.today, self.chat, self.stairs, self.ask, self.lang)
                                  if w is not None and w.isVisible()] + [self._hello_box()])
        if self._wave:
            self._wave(ah + 16 + ch + 10 + 60)
