from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QSystemTrayIcon

from peripheral_battery.models import DeviceStatus
from peripheral_battery.settings import Settings
from peripheral_battery.ui.menu import AppMenu


def _render_icon(text: str, dim: bool) -> QIcon:
    size = 64
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = QFont("Segoe UI", 30 if len(text) <= 2 else 24)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor(150, 150, 150) if dim else QColor(255, 255, 255))
    p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return QIcon(pm)


class BatteryTrayIcon(QObject):
    """Notification-area fallback that works with any taskbar layout."""

    clicked = Signal()

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.icon = QSystemTrayIcon(self)
        self.menu = AppMenu(settings)
        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._activated)
        self._statuses: list[DeviceStatus] = []
        self._update_icon()

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.clicked.emit()

    def set_statuses(self, statuses: list[DeviceStatus]) -> None:
        self._statuses = statuses
        self._update_icon()

    def _update_icon(self) -> None:
        first = next((s for s in self._statuses if s.percent is not None), None)
        if first is None:
            self.icon.setIcon(_render_icon("--", True))
        else:
            self.icon.setIcon(_render_icon(str(first.percent), first.stale or not first.connected))
        lines = []
        for s in self._statuses:
            stale = f" ({s.age_text()})" if s.stale else ""
            charge = " 充電中" if s.charging else ""
            lines.append(f"{s.short_name}: {s.percent_text}{charge}{stale}")
        self.icon.setToolTip("\n".join(lines) or "Peripheral Battery Bar")

    def set_visible(self, visible: bool) -> None:
        self.icon.setVisible(visible)
