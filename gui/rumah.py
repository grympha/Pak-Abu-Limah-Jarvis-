"""gui/rumah.py — the Rumah Kayu layout's pieces.

RumahHeader   roof line with the carved fan, brand, greeting, clock, dates,
              and the EN / BM switch.
GlassCard     a rounded glass card with a carved strip along its top.
PrayerCard    today's JAKIM times as a timeline, the next one marked, and a
              countdown. Fetches off the Qt thread, delivers by signal.
ComputerCard  CPU, memory and disk as rings.
ChatView      the conversation as bubbles, fed the same "Speaker: text" lines
              the log gets.
AskBar        attach, type, mic (mute), stop — round, at the foot of the arch.
StairDock     six tiles that step up like the stairs of a Malay house.

Every widget here is built and changed on the Qt thread. Words come from
locales (keys "rumah.*") in the window language; retranslate() puts them in
again after the language is switched. Colours come from C at paint time, so
the day/night palettes and re-themes follow without rebuilding.
"""
from __future__ import annotations

import datetime as dt
import math
import re
import string
import threading
import time

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from gui.style import px_font, scroll_css
from gui.theme import C

# ── words ────────────────────────────────────────────────────────────────────
_DAYS = {"en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
         "ms": ("Isnin", "Selasa", "Rabu", "Khamis", "Jumaat", "Sabtu", "Ahad")}
_MONTHS = {"en": ("January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December"),
           "ms": ("Januari", "Februari", "Mac", "April", "Mei", "Jun", "Julai", "Ogos",
                  "September", "Oktober", "November", "Disember")}
_HIJRI = {"en": ("Muharram", "Safar", "Rabi al-Awwal", "Rabi al-Thani", "Jumada al-Ula",
                 "Jumada al-Akhirah", "Rajab", "Sha'ban", "Ramadan", "Shawwal",
                 "Dhu al-Qa'dah", "Dhu al-Hijjah"),
          "ms": ("Muharam", "Safar", "Rabiulawal", "Rabiulakhir", "Jamadilawal", "Jamadilakhir",
                 "Rejab", "Syaaban", "Ramadan", "Syawal", "Zulkaedah", "Zulhijah")}
# JAKIM field → the name used in Malaysia (the same in both languages)
PRAYERS = (("fajr", "Subuh"), ("dhuhr", "Zohor"), ("asr", "Asar"), ("maghrib", "Maghrib"), ("isha", "Isyak"))


class _Holes(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def lang() -> str:
    try:
        from core import i18n
        tag = i18n._cached_tag()
    except Exception:
        tag = "en"
    return tag if tag in ("en", "ms") else "en"


def tr(key: str, **values) -> str:
    """A rumah.* sentence in the window language (English when missing)."""
    try:
        from core import i18n
        text = i18n.lookup(key, lang()) or key
    except Exception:
        text = key
    if values:
        try:
            text = string.Formatter().vformat(text, (), _Holes(values))
        except Exception:
            pass
    return text


def date_text(d: dt.datetime, tag: str | None = None) -> str:
    tag = tag if tag in _DAYS else lang()
    return f"{_DAYS[tag][d.weekday()]}, {d.day} {_MONTHS[tag][d.month - 1]} {d.year}"


_HIJRI_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


def hijri_text(h, tag: str | None = None) -> str:
    tag = tag if tag in _HIJRI else lang()
    m = _HIJRI_RE.match(h) if isinstance(h, str) else None
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not (1 <= mo <= 12 and 1 <= d <= 30):
        return ""
    return f"{d} {_HIJRI[tag][mo - 1]} {y}"


def greeting(hour: int, name: str = "") -> str:
    if 5 <= hour < 12:
        key = "morning"
    elif 12 <= hour < 15:
        key = "noon"
    elif 15 <= hour < 19:
        key = "evening"
    else:
        key = "night"
    word = tr(f"rumah.greet.{key}")
    name = (name or "").strip()
    return f"{word}, {name}." if name else f"{word}."


def _minutes(hhmm: str) -> int | None:
    try:
        h, m = hhmm.split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return None


def next_prayer_text(day, now: dt.datetime) -> str:
    """'Maghrib dalam 1 jam 10 minit', or the 'Isyak has passed' line."""
    if not isinstance(day, dict):
        return ""
    t = now.hour * 60 + now.minute
    for field, name in PRAYERS:
        at = _minutes(day.get(field) or "")
        if at is not None and at > t:
            left = at - t
            if left >= 60:
                return tr("rumah.prayer.next", name=name, h=left // 60, m=left % 60)
            return tr("rumah.prayer.next_min", name=name, m=left)
    return tr("rumah.prayer.done") if any(day.get(f) for f, _ in PRAYERS) else ""


def _col(hexv: str, a: float = 1.0) -> QColor:
    c = QColor(hexv)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _label(text: str = "", size: float = 11, weight=QFont.Weight.Normal, colour: str = "TEXT",
           spacing: float = 0.0) -> QLabel:
    lb = QLabel(text)
    lb.setFont(px_font(size, weight, spacing=spacing))
    lb.setStyleSheet(f"color: {getattr(C, colour)}; background: transparent;")
    lb.setProperty("rumah_colour", colour)
    return lb


def restyle_labels(root: QWidget) -> None:
    """Re-read C for every label made by _label (after a palette swap)."""
    for lb in root.findChildren(QLabel):
        key = lb.property("rumah_colour")
        if key:
            lb.setStyleSheet(f"color: {getattr(C, key)}; background: transparent;")


# ── glass card ───────────────────────────────────────────────────────────────
class GlassCard(QFrame):
    """Rounded glass with a carved (scalloped) strip along the top."""

    def __init__(self, title_key: str, parent=None):
        super().__init__(parent)
        self._title_key = title_key
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setStyleSheet("background: transparent;")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 26, 18, 14)
        outer.setSpacing(8)
        head = QHBoxLayout()
        self._title = _label("", 10.5, QFont.Weight.DemiBold, "PRI", spacing=2.6)
        self._sub = _label("", 10.5, colour="TEXT_DIM")
        head.addWidget(self._title)
        head.addStretch()
        head.addWidget(self._sub)
        outer.addLayout(head)
        self.body = QVBoxLayout()
        self.body.setSpacing(6)
        outer.addLayout(self.body, 1)
        self.retranslate_title()

    def title(self) -> str:
        return self._title.text()

    def set_sub(self, text: str) -> None:
        self._sub.setText(text)

    def retranslate_title(self) -> None:
        self._title.setText(tr(self._title_key))

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if getattr(self, "kl_glass", False):      # the KL screen: cut-corner glass, no carving
            c = 14.0
            path = QPainterPath(QPointF(r.left(), r.top()))
            for x, y in ((r.right() - c, r.top()), (r.right(), r.top() + c), (r.right(), r.bottom()),
                         (r.left() + c, r.bottom()), (r.left(), r.bottom() - c)):
                path.lineTo(x, y)
            path.closeSubpath()
            a = getattr(self, "fill_alpha", 0.74)
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, _col(C.PANEL2, a)); g.setColorAt(1, _col(C.DARK, min(1.0, a + .05)))
            p.fillPath(path, QBrush(g))
            p.setPen(QPen(_col(C.PRI, 0.45), 1.0))
            p.drawPath(path)
            p.end()
            return
        path = QPainterPath()
        path.addRoundedRect(r, 16, 16)
        p.fillPath(path, _col(C.PANEL, getattr(self, "fill_alpha", 0.74)))   # KL screen sets it higher
        p.save()
        p.setClipPath(path)
        strip = QRectF(r.left(), r.top(), r.width(), 14)
        p.fillRect(strip, _col(C.PRI, 0.10))
        p.setPen(QPen(_col(C.PRI, 0.40), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        x = r.left() + 10
        while x < r.right():
            p.drawArc(QRectF(x - 7, r.top() + 7, 14, 14), 0, 180 * 16)
            x += 20
        p.setPen(QPen(_col(C.PRI, 0.28), 1.0))
        p.drawLine(QPointF(r.left(), r.top() + 14), QPointF(r.right(), r.top() + 14))
        p.restore()
        p.setPen(QPen(_col(C.PRI, 0.30), 1.0))
        p.drawPath(path)
        p.end()


# ── prayer card ──────────────────────────────────────────────────────────────
class _Timeline(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[tuple[str, str, str]] = []
        self.setMinimumHeight(5 * 30)

    def sizeHint(self) -> QSize:
        return QSize(220, 5 * 30)

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive() or not self.rows:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = self.width()
        step = max(24.0, min(32.0, self.height() / max(1, len(self.rows))))
        x0 = 8.0
        p.setPen(QPen(_col(C.PRI, 0.28), 2))
        p.drawLine(QPointF(x0, step / 2), QPointF(x0, step * (len(self.rows) - 0.5)))
        for i, (name, at, state) in enumerate(self.rows):
            y = step * (i + 0.5)
            if state == "next":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_col(C.GREEN, 0.22)))
                p.drawEllipse(QPointF(x0, y), 9, 9)
                p.setBrush(QBrush(_col(C.GREEN)))
                p.drawEllipse(QPointF(x0, y), 5.5, 5.5)
                col, weight = _col(C.TEXT), QFont.Weight.DemiBold
            elif state == "done":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(_col(C.PRI, 0.55)))
                p.drawEllipse(QPointF(x0, y), 5, 5)
                col, weight = _col(C.TEXT_DIM), QFont.Weight.Normal
            else:
                p.setPen(QPen(_col(C.PRI, 0.45), 1.6))
                p.setBrush(QBrush(_col(C.BG)))
                p.drawEllipse(QPointF(x0, y), 5, 5)
                col, weight = _col(C.TEXT_MED), QFont.Weight.Normal
            p.setFont(px_font(13.5, weight))
            p.setPen(QPen(col))
            p.drawText(QRectF(x0 + 18, y - 11, W - 90, 22), Qt.AlignmentFlag.AlignVCenter, name)
            p.drawText(QRectF(W - 70, y - 11, 66, 22),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, at)
        p.end()


class PrayerCard(GlassCard):
    """JAKIM prayer times for the saved area (Kuala Lumpur when none)."""
    _got = pyqtSignal(object, str)          # (day dict or None, place) from the worker

    def __init__(self, parent=None):
        super().__init__("rumah.prayer.title", parent)
        self._line = _Timeline()
        self.body.addWidget(self._line, 1)
        self._count = _label("", 11.5, colour="GREEN")
        self._count.setWordWrap(True)
        self.body.addWidget(self._count)
        self._day = None
        self._place = ""
        self._busy = False
        self._got.connect(self.set_day)
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._minute)
        self._fetch_tmr = QTimer(self)
        self._fetch_tmr.timeout.connect(self.fetch)
        self.on_hijri = None                 # callable(str) — the header shows it

    # data
    def start(self) -> None:
        """Fetch now and every 30 minutes; refresh the countdown every 20 s."""
        self.fetch()
        self._fetch_tmr.start(30 * 60 * 1000)
        self._tick.start(20 * 1000)

    def fetch(self) -> None:
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._work, name="rumah-prayer", daemon=True).start()

    def _work(self) -> None:
        day, place = None, ""
        try:
            from plugins import malaysia as M
            zone, place = M._zone_for(None, None)
            day = M._fetch_day(zone)
        except Exception as e:
            print(f"[Rumah] prayer times not fetched: {type(e).__name__}: {e}")
        self._busy = False
        self._got.emit(day, place or "Kuala Lumpur")

    def set_day(self, day, place: str = "", now: dt.datetime | None = None) -> None:
        self._day = day if isinstance(day, dict) else None
        self._place = place or self._place
        self.set_sub(self._place)
        self._render(now)
        if self._day and callable(self.on_hijri):
            try:
                self.on_hijri(self._day.get("hijri") or "")
            except Exception:
                pass

    def _minute(self) -> None:
        self._render()

    def _now(self) -> dt.datetime:
        try:
            from plugins.malaysia import _now
            return _now().replace(tzinfo=None)
        except Exception:
            return dt.datetime.now()

    def _render(self, now: dt.datetime | None = None) -> None:
        now = now or self._now()
        if not self._day:
            self._line.rows = []
            self._count.setText(tr("rumah.prayer.offline"))
            self._count.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            self._count.setProperty("rumah_colour", "TEXT_DIM")
            self._line.update()
            return
        t = now.hour * 60 + now.minute
        rows, marked = [], False
        for field, name in PRAYERS:
            at = self._day.get(field) or "--:--"
            m = _minutes(at)
            if m is not None and m <= t:
                state = "done"
            elif m is not None and not marked:
                state, marked = "next", True
            else:
                state = ""
            rows.append((name, at, state))
        self._line.rows = rows
        self._count.setText("● " + next_prayer_text(self._day, now))
        self._count.setStyleSheet(f"color: {C.GREEN}; background: transparent;")
        self._count.setProperty("rumah_colour", "GREEN")
        self._line.update()

    def rows(self) -> list[tuple[str, str, str]]:
        return list(self._line.rows)

    def retranslate(self) -> None:
        self.retranslate_title()
        self._render()


# ── computer card ────────────────────────────────────────────────────────────
class _Ring(QWidget):
    def __init__(self, key: str, colour: str = "PRI", parent=None):
        super().__init__(parent)
        self.key, self.colour, self.value = key, colour, 0.0
        self.setMinimumSize(70, 82)

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W = self.width()
        d = min(W - 10, 58)
        box = QRectF((W - d) / 2, 2, d, d)
        p.setPen(QPen(_col(C.PRI, 0.22), 5))
        p.drawEllipse(box)
        col = C.RED if self.value >= 85 else getattr(C, self.colour)
        pen = QPen(_col(col), 5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(box, 90 * 16, -int(360 * 16 * max(0.0, min(100.0, self.value)) / 100))
        p.setPen(QPen(_col(C.TEXT)))
        p.setFont(px_font(12, QFont.Weight.DemiBold))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, f"{self.value:.0f}%")
        p.setPen(QPen(_col(C.TEXT_MED)))
        p.setFont(px_font(10, QFont.Weight.DemiBold, spacing=1.2))
        p.drawText(QRectF(0, d + 6, W, 16), Qt.AlignmentFlag.AlignCenter, tr(self.key))
        p.end()


class ComputerCard(GlassCard):
    def __init__(self, parent=None):
        super().__init__("rumah.computer.title", parent)
        row = QHBoxLayout()
        row.setSpacing(4)
        self._rings = (_Ring("rumah.computer.cpu"), _Ring("rumah.computer.memory"),
                       _Ring("rumah.computer.disk", "ACC"))
        for r in self._rings:
            row.addWidget(r, 1)
        self.body.addLayout(row)
        self._windows = None

    def set_values(self, cpu: float, mem: float, disk: float) -> None:
        for r, v in zip(self._rings, (cpu, mem, disk)):
            try:
                r.value = max(0.0, min(100.0, float(v)))
            except (TypeError, ValueError):
                r.value = 0.0
            r.update()

    def values(self) -> tuple:
        return tuple(round(r.value) for r in self._rings)

    def set_windows(self, n) -> None:
        self._windows = n
        self.set_sub(tr("rumah.computer.windows", n=n) if isinstance(n, int) else "")

    def retranslate(self) -> None:
        self.retranslate_title()
        self.set_windows(self._windows)
        for r in self._rings:
            r.update()


# ── chat ─────────────────────────────────────────────────────────────────────
class ChatView(GlassCard):
    """The conversation as bubbles. Fed the same lines as the log."""
    MAX = 160
    _TAGS = {"sys", "err", "file", "quiz"}

    def __init__(self, ai_name: str = "Pak Abu", parent=None):
        super().__init__("rumah.chat.title", parent)
        self._ai = (ai_name or "Pak Abu").strip().lower()
        self._items: list[tuple[str, QWidget]] = []
        self._area = QScrollArea()
        self._area.setWidgetResizable(True)
        self._area.setFrameShape(QFrame.Shape.NoFrame)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setStyleSheet("QScrollArea { background: transparent; border: none; }" + scroll_css())
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        self._col = QVBoxLayout(inner)
        self._col.setContentsMargins(0, 0, 6, 0)
        self._col.setSpacing(8)
        self._col.addStretch(1)
        self._area.setWidget(inner)
        self.body.addWidget(self._area, 1)
        self.set_sub(tr("rumah.chat.today"))
        # Follow the newest message. A wrapped bubble only gets its height after
        # layout, so stay pinned while the range grows, unless the reader has
        # scrolled up to read something older.
        self._stick = True
        bar = self._area.verticalScrollBar()
        bar.rangeChanged.connect(self._follow)
        bar.valueChanged.connect(self._note_scroll)

    def _at_bottom(self) -> bool:
        bar = self._area.verticalScrollBar()
        return bar.value() >= bar.maximum() - 4

    def _note_scroll(self, _v: int) -> None:
        self._stick = self._at_bottom()

    def _follow(self, _lo: int = 0, hi: int = 0) -> None:
        if self._stick:
            self._area.verticalScrollBar().setValue(self._area.verticalScrollBar().maximum())

    def set_ai_name(self, name: str) -> None:
        self._ai = (name or "Pak Abu").strip().lower()

    def _kind(self, text: str) -> tuple[str, str]:
        head, sep, rest = text.partition(":")
        low = text.lower()
        if low.startswith("you:"):
            return "you", rest.strip()
        if sep and (low.startswith(self._ai + ":") or low.startswith("jarvis:")):
            return "ai", rest.strip()
        key = head.strip().lower()
        if sep and key in self._TAGS:
            return ("err" if key == "err" else "sys"), rest.strip()
        return ("err" if "err" in low[:5] else "sys"), text.strip()

    def add_line(self, text: str) -> None:
        kind, words = self._kind(str(text or ""))
        if not words:
            return
        stamp = time.strftime("%H:%M")
        if kind in ("you", "ai"):
            w = self._bubble(kind, words, stamp)
        else:
            # the same note again since anyone last spoke (reconnects, "no microphone")
            # replaces the old copy instead of stacking up
            for i in range(len(self._items) - 1, -1, -1):
                k, old = self._items[i]
                if k in ("you", "ai"):
                    break
                if getattr(old, "_note", None) == words:
                    self._items.pop(i)
                    old.setParent(None)
                    old.deleteLater()
                    break
            w = _label(words, 10.5, colour="RED" if kind == "err" else "TEXT_DIM")
            w._note = words
            w.setWordWrap(True)
            w.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._col.insertWidget(self._col.count(), w)
        self._items.append((kind, w))
        while len(self._items) > self.MAX:
            _k, old = self._items.pop(0)
            old.setParent(None)
            old.deleteLater()
        if kind == "you":
            self._stick = True                  # your own question: jump to it
        self._follow()

    def _bubble(self, kind: str, words: str, stamp: str) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        b = QLabel(f"{words}")
        b.setWordWrap(True)
        b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        b.setFont(px_font(13))
        b.setMaximumWidth(270)
        b.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        if kind == "you":
            b.setStyleSheet(f"QLabel {{ color: {C.TEXT_MED}; background: {C.PANEL2}; border: 1px solid {C.BORDER_A};"
                            f" border-radius: 12px; border-bottom-right-radius: 3px; padding: 7px 11px; }}")
            h.addStretch(1)
            h.addWidget(b)
        else:
            b.setStyleSheet(f"QLabel {{ color: {C.TEXT}; background: {C.PRI_GHO}; border: 1px solid {C.ACC};"
                            f" border-radius: 12px; border-bottom-left-radius: 3px; padding: 7px 11px; }}")
            h.addWidget(b)
            h.addStretch(1)
        b.setToolTip(stamp)
        return row

    def kinds(self) -> list[str]:
        return [k for k, _w in self._items]

    def retranslate(self) -> None:
        self.retranslate_title()
        self.set_sub(tr("rumah.chat.today"))


# ── ask bar ──────────────────────────────────────────────────────────────────
class _RoundButton(QPushButton):
    def __init__(self, kind: str, size: int, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.muted = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        hover = self.underMouse()
        if self.kind == "mic":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(_col(C.TEXT_DIM if self.muted else C.ACC, 1.0 if hover else 0.92)))
            p.drawEllipse(r)
            ink = QColor("#ffffff")
            cx, cy, s = r.center().x(), r.center().y(), r.width() / 2
            pen = QPen(ink, 1.8)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(cx - s * 0.18, cy - s * 0.46, s * 0.36, s * 0.6), s * 0.18, s * 0.18)
            p.drawArc(QRectF(cx - s * 0.34, cy - s * 0.32, s * 0.68, s * 0.62), 200 * 16, 140 * 16)
            p.drawLine(QPointF(cx, cy + s * 0.3), QPointF(cx, cy + s * 0.46))
            if self.muted:
                p.drawLine(QPointF(cx - s * 0.45, cy - s * 0.45), QPointF(cx + s * 0.45, cy + s * 0.45))
        else:
            from gui.widgets import paint_icon
            col = _col(C.PRI if hover else C.TEXT_DIM)
            paint_icon(p, {"attach": "plus", "stop": "stop", "send": "send"}.get(self.kind, self.kind),
                       r.adjusted(r.width() * 0.22, r.height() * 0.22, -r.width() * 0.22, -r.height() * 0.22), col)
        p.end()


class AskBar(QFrame):
    """Attach · the typed line · stop · mic. The line edit is the window's own
    (so everything that reads or sends it keeps working)."""

    def __init__(self, edit: QLineEdit, on_attach, on_mic, on_stop, ai_name: str = "Pak Abu", parent=None):
        super().__init__(parent)
        self._edit, self._ai_name = edit, ai_name or "Pak Abu"
        self.setFixedHeight(54)
        self.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 7, 8, 7)
        row.setSpacing(8)
        self._attach = _RoundButton("attach", 34)
        self._attach.clicked.connect(on_attach)
        row.addWidget(self._attach)
        edit.setParent(self)
        edit.setFont(px_font(14))
        edit.setStyleSheet(f"QLineEdit {{ background: transparent; color: {C.TEXT}; border: none; padding: 0;"
                           f" selection-background-color: {C.PRI_GHO}; }}")
        row.addWidget(edit, 1)
        self._stop = _RoundButton("stop", 34)
        self._stop.clicked.connect(on_stop)
        row.addWidget(self._stop)
        self._mic = _RoundButton("mic", 40)
        self._mic.clicked.connect(on_mic)
        row.addWidget(self._mic)
        self.retranslate()

    def set_muted(self, muted: bool) -> None:
        self._mic.muted = bool(muted)
        self._mic.update()

    def set_ai_name(self, name: str) -> None:
        self._ai_name = name or self._ai_name
        self.retranslate()

    def retranslate(self) -> None:
        self._edit.setPlaceholderText(tr("rumah.ask.placeholder", name=self._ai_name))
        self._attach.setToolTip(tr("rumah.ask.attach"))
        self._mic.setToolTip(tr("rumah.ask.mic"))
        self._stop.setToolTip(tr("rumah.ask.stop"))

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, r.height() / 2, r.height() / 2)
        p.fillPath(path, _col(C.PANEL, 0.82))
        p.setPen(QPen(_col(C.PRI, 0.45 if self._edit.hasFocus() else 0.28), 1.2))
        p.drawPath(path)
        p.end()


# ── stair dock ───────────────────────────────────────────────────────────────
class _Stair(QPushButton):
    def __init__(self, key: str, icon: str, height: int, parent=None):
        super().__init__(parent)
        self.key, self.icon = key, icon
        self.setFixedSize(108, height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCheckable(False)
        self.lit = False

    def paintEvent(self, _):
        from gui.widgets import paint_icon
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 2.5, -0.5, -0.5)
        on = self.underMouse() or self.lit or self.isDown()
        path = QPainterPath()
        path.addRoundedRect(r, 10, 10)
        p.fillPath(path, _col(C.PANEL, 0.80 if not on else 0.95))
        p.setPen(QPen(_col(C.PRI, 0.55 if on else 0.28), 1.0))
        p.drawPath(path)
        p.setPen(QPen(_col(C.PRI), 2.0))
        p.drawLine(QPointF(r.left() + 8, r.top()), QPointF(r.right() - 8, r.top()))
        col = _col(C.PRI if on else C.TEXT_MED)
        paint_icon(p, self.icon, QRectF(r.center().x() - 9, r.top() + 10, 18, 18), col)
        p.setPen(QPen(col))
        p.setFont(px_font(10, QFont.Weight.DemiBold, spacing=1.6))
        p.drawText(QRectF(r.left(), r.top() + 32, r.width(), 18), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()


class StairDock(QWidget):
    KEYS = ("setup", "controls", "look", "plugins", "memory", "screen")
    _ICONS = {"setup": "gear", "controls": "sliders", "look": "look", "plugins": "plug",
              "memory": "chip", "screen": "expand"}
    _HEIGHTS = (58, 66, 74, 74, 66, 58)

    def __init__(self, actions: dict, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: transparent;")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 10)
        row.setSpacing(8)
        row.addStretch(1)
        self.tiles: dict[str, _Stair] = {}
        for key, hgt in zip(self.KEYS, self._HEIGHTS):
            b = _Stair(key, self._ICONS[key], hgt)
            fn = actions.get(key)
            if callable(fn):
                b.clicked.connect(lambda _c=False, f=fn: f())
            row.addWidget(b, 0, Qt.AlignmentFlag.AlignBottom)
            self.tiles[key] = b
        row.addStretch(1)
        self.retranslate()

    def retranslate(self) -> None:
        for key, b in self.tiles.items():
            b.setText(tr(f"rumah.dock.{key}"))
            b.update()


# ── header ───────────────────────────────────────────────────────────────────
class _MiniEmblem(QWidget):
    def __init__(self, emblem: str, parent=None):
        super().__init__(parent)
        self.emblem = emblem
        self.setFixedSize(44, 44)

    def paintEvent(self, _):
        from gui.emblems import FLAT        # small picker icon: the flat drawing
        p = QPainter(self)
        if not p.isActive():
            return
        fn = FLAT.get(self.emblem) or FLAT["keris"]
        fn(p, 22, 22, 21, 0.0, False)
        p.end()


class _LangSwitch(QWidget):
    """EN | BM — two small segments; the lit one is the window language."""

    def __init__(self, on_pick, parent=None):
        super().__init__(parent)
        self._on_pick = on_pick
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._btns = {}
        for tag, text in (("en", "EN"), ("ms", "BM")):
            b = QPushButton(text)
            b.setFixedSize(38, 22)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.setFont(px_font(10, QFont.Weight.DemiBold, spacing=1.2))
            b.clicked.connect(lambda _c=False, t=tag: self._pick(t))
            row.addWidget(b)
            self._btns[tag] = b
        self.refresh()

    def _pick(self, tag: str) -> None:
        if callable(self._on_pick):
            self._on_pick(tag)
        self.refresh()

    def refresh(self) -> None:
        cur = lang()
        for tag, b in self._btns.items():
            on = tag == cur
            b.setStyleSheet(
                f"QPushButton {{ color: {C.BG if on else C.TEXT_MED}; background: {C.PRI if on else 'transparent'};"
                f" border: 1px solid {C.PRI}; }}"
                f"QPushButton:hover {{ color: {C.BG if on else C.PRI}; }}")


class RumahHeader(QWidget):
    """The roof: gable lines, carved fan and crossed ends; brand, greeting,
    clock, dates, language switch."""

    def __init__(self, ai_name: str, user_name: str, emblem: str, on_language, parent=None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self.setStyleSheet("background: transparent;")
        self._user = user_name or ""
        self._hijri_raw = ""
        lay = QHBoxLayout(self)
        lay.setContentsMargins(26, 14, 26, 10)
        lay.setSpacing(12)
        self.mini = _MiniEmblem(emblem)
        lay.addWidget(self.mini, 0, Qt.AlignmentFlag.AlignTop)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        self._name = _label((ai_name or "Pak Abu").upper(), 22, QFont.Weight.Normal, "PRI", spacing=6)
        self._tag = _label("", 10, QFont.Weight.DemiBold, "TEXT_DIM", spacing=3)
        brand.addWidget(self._name)
        brand.addWidget(self._tag)
        brand.addStretch()
        lay.addLayout(brand)
        lay.addStretch(1)
        centre = QVBoxLayout()
        centre.addStretch(1)
        self._greet = _label("", 14, colour="TEXT_MED")
        self._greet.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        f = self._greet.font()
        f.setItalic(True)
        self._greet.setFont(f)
        centre.addWidget(self._greet)
        lay.addLayout(centre)
        lay.addStretch(1)
        right = QVBoxLayout()
        right.setSpacing(2)
        top = QHBoxLayout()
        top.addStretch(1)
        self.switch = _LangSwitch(on_language)
        self.switch.setToolTip(tr("rumah.lang.tip"))
        top.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addSpacing(12)
        self._clock = _label("00:00", 28, QFont.Weight.Light, "TEXT", spacing=1.5)
        top.addWidget(self._clock)
        right.addLayout(top)
        self._date = _label("", 11, colour="TEXT_MED")
        self._date.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self._date)
        right.addStretch()
        lay.addLayout(right)
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self.tick)
        self._tmr.start(1000)
        self.retranslate()

    def tagline(self) -> str:
        return self._tag.text()

    def set_names(self, ai_name: str, user_name: str) -> None:
        self._name.setText((ai_name or "Pak Abu").upper())
        self._user = user_name or ""
        self.tick()

    def set_hijri(self, raw: str) -> None:
        self._hijri_raw = raw or ""
        self.tick()

    def set_emblem(self, emblem: str) -> None:
        self.mini.emblem = emblem
        self.mini.update()

    def tick(self) -> None:
        now = dt.datetime.now()
        self._clock.setText(now.strftime("%H:%M"))
        h = hijri_text(self._hijri_raw)
        self._date.setText(date_text(now) + (f"  ·  {h}" if h else ""))
        self._greet.setText(greeting(now.hour, self._user))

    def retranslate(self) -> None:
        self._tag.setText(tr("rumah.tagline"))
        self.switch.setToolTip(tr("rumah.lang.tip"))
        self.switch.refresh()
        self.tick()

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()
        cx = W / 2
        peak, peak2 = 8.0, 20.0
        x_l, x_r = W * 0.20, W * 0.80
        p.setPen(QPen(_col(C.PRI, 0.95), 2.0))
        p.drawLine(QPointF(x_l, H - 1), QPointF(cx, peak))
        p.drawLine(QPointF(cx, peak), QPointF(x_r, H - 1))
        p.setPen(QPen(_col(C.PRI, 0.35), 1.0))
        p.drawLine(QPointF(x_l + W * 0.04, H - 1), QPointF(cx, peak2))
        p.drawLine(QPointF(cx, peak2), QPointF(x_r - W * 0.04, H - 1))
        for k in (-2, -1, 1, 2):        # the tebar layar fan under the peak
            p.drawLine(QPointF(cx, peak2), QPointF(cx + k * W * 0.05, H - 1))
        p.setPen(QPen(_col(C.PRI), 3.0))  # crossed gable ends (silang gunting)
        p.drawLine(QPointF(cx - 16, 0), QPointF(cx, peak + 6))
        p.drawLine(QPointF(cx + 16, 0), QPointF(cx, peak + 6))
        p.setPen(QPen(_col(C.PRI, 0.28), 1.0))
        p.drawLine(QPointF(0, H - 1), QPointF(W, H - 1))
        p.end()
