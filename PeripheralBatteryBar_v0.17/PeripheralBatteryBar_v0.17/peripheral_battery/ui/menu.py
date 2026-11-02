from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu

from peripheral_battery import __version__
from peripheral_battery.settings import INTERVAL_CHOICES, Settings


def _interval_label(sec: int) -> str:
    return f"{sec // 60}分" if sec % 60 == 0 else f"{sec}秒"


class AppMenu(QMenu):
    """Context menu shared by the taskbar bar and the tray icon."""

    refresh_requested = Signal()
    diagnostics_requested = Signal()
    autostart_toggled = Signal(bool)
    tray_mode_toggled = Signal(bool)
    show_absent_toggled = Signal(bool)
    logging_toggled = Signal(bool)
    interval_selected = Signal(int)
    quit_requested = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.addAction("今すぐ更新").triggered.connect(self.refresh_requested.emit)
        self.addSeparator()

        self.interval_actions: dict[int, object] = {}
        sub = self.addMenu("更新間隔")
        group = QActionGroup(sub)
        group.setExclusive(True)
        for sec in INTERVAL_CHOICES:
            act = sub.addAction(_interval_label(sec))
            act.setCheckable(True)
            group.addAction(act)
            act.triggered.connect(lambda _=False, s=sec: self.interval_selected.emit(s))
            self.interval_actions[sec] = act

        self.autostart_action = self.addAction("Windows起動時に自動起動")
        self.autostart_action.setCheckable(True)
        self.autostart_action.toggled.connect(self.autostart_toggled.emit)

        self.tray_action = self.addAction("通知領域アイコンで表示")
        self.tray_action.setCheckable(True)
        self.tray_action.toggled.connect(self.tray_mode_toggled.emit)

        self.absent_action = self.addAction("未接続のデバイスも表示")
        self.absent_action.setCheckable(True)
        self.absent_action.toggled.connect(self.show_absent_toggled.emit)

        self.logging_action = self.addAction("診断ログを記録(既定: オフ)")
        self.logging_action.setCheckable(True)
        self.logging_action.toggled.connect(self.logging_toggled.emit)
        self.addAction("診断ログを開く").triggered.connect(self.diagnostics_requested.emit)

        self.addSeparator()
        version = self.addAction(f"Peripheral Battery Bar v{__version__}")
        version.setEnabled(False)
        self.addAction("終了").triggered.connect(self.quit_requested.emit)
        self.sync_from(settings)

    def sync_from(self, s: Settings) -> None:
        for sec, act in self.interval_actions.items():
            act.setChecked(sec == s.refresh_interval_sec)
        for act, value in (
            (self.autostart_action, s.autostart),
            (self.tray_action, s.display_mode == "tray"),
            (self.absent_action, s.show_absent_devices),
            (self.logging_action, s.logging_enabled),
        ):
            act.blockSignals(True)
            act.setChecked(value)
            act.blockSignals(False)
