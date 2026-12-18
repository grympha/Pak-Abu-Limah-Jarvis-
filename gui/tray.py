"""gui/tray.py - PAK ABU: minimise to the system tray.

Minimising the window, or its close button (X / Alt+F4), hides it to the
tray instead of quitting; the assistant keeps listening. Quit is in the
tray menu (and "shut down" by voice still exits on its own path). Click the tray icon to bring the window back.
Right-click: Show, Mute / Unmute, Restart, Quit.

Qt thread only (built by ui.JarvisUI right after the window). Without a
system tray (some Linux desktops) minimise works as it always did.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from core.relaunch import current_command, relaunch_after_exit
from gui.theme import C

_ICO = Path(__file__).resolve().parent.parent / "config" / "jarvis.ico"


def _icon(win) -> QIcon:
    if _ICO.exists():
        ic = QIcon(str(_ICO))
        if not ic.isNull():
            return ic
    ic = win.windowIcon()
    if not ic.isNull():
        return ic
    pm = QPixmap(32, 32)                      # last resort: a plain gold dot
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(C.PRI))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(3, 3, 26, 26)
    p.end()
    return QIcon(pm)


class Tray(QObject):
    available = staticmethod(QSystemTrayIcon.isSystemTrayAvailable)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self._told = False
        self._quitting = False
        self.icon = QSystemTrayIcon(_icon(win), win)
        self.menu = QMenu()
        self.act_show = QAction("Show", self.menu)
        self.act_show.triggered.connect(self.restore)
        self.act_mute = QAction("Mute", self.menu)
        self.act_mute.triggered.connect(self._mute)
        self.act_restart = QAction("Restart", self.menu)
        self.act_restart.triggered.connect(self._restart)
        self.act_quit = QAction("Quit", self.menu)
        self.act_quit.triggered.connect(self._quit)
        for a in (self.act_show, self.act_mute):
            self.menu.addAction(a)
        self.menu.addSeparator()
        self.menu.addAction(self.act_restart)
        self.menu.addAction(self.act_quit)
        self.menu.aboutToShow.connect(self._refresh)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)
        self._refresh()
        if self.available():
            self.icon.show()
        win.installEventFilter(self)

    # ── window -> tray ───────────────────────────────────────────────────────
    def eventFilter(self, obj, ev):
        if (obj is self.win and ev.type() == QEvent.Type.Close
                and not self._quitting and self.available()):
            app = QApplication.instance()
            if not (app and app.isSavingSession()):   # Windows logging off: let it close
                ev.ignore()
                self.icon.show()
                self.win.hide()
                self._note()
                return True
        if (obj is self.win and ev.type() == QEvent.Type.WindowStateChange
                and self.win.windowState() & Qt.WindowState.WindowMinimized
                and self.available()):
            # After the state change has finished, or Windows re-shows it.
            QTimer.singleShot(0, self._to_tray)
        return False

    def _to_tray(self) -> None:
        if not self.win.windowState() & Qt.WindowState.WindowMinimized:
            return
        self.icon.show()
        self.win.hide()
        self._note()

    def _note(self) -> None:
        if not self._told:
            self._told = True
            self.icon.showMessage(self._name(), "Still here in the tray - click the icon to open.",
                                  QSystemTrayIcon.MessageIcon.Information, 3000)

    # ── tray -> window ───────────────────────────────────────────────────────
    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def restore(self) -> None:
        w = self.win
        w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
        w.showNormal()
        w.raise_()
        w.activateWindow()

    def _mute(self) -> None:
        self.win._toggle_mute()
        self._refresh()

    def _restart(self) -> None:
        """Start a helper that waits for this copy to end and starts a new one, then quit."""
        import os
        cmd = current_command()
        if not relaunch_after_exit(os.getpid(), cmd[1:], python=cmd[0]):
            self.icon.showMessage(self._name(), "Couldn't restart - the restart helper didn't start. "
                                  "Use Quit and open it again.",
                                  QSystemTrayIcon.MessageIcon.Warning, 5000)
            return
        self._quit()

    def _quit(self) -> None:
        self._quitting = True
        self.icon.hide()
        self.win.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()          # a hidden window closing does not end the loop by itself

    def _name(self) -> str:
        return getattr(self.win, "_assistant_name", "") or "Assistant"

    def _refresh(self) -> None:
        self.icon.setToolTip(f"{self._name()} - listening" if not self.win._muted
                             else f"{self._name()} - muted")
        self.act_mute.setText("Unmute" if self.win._muted else "Mute")
