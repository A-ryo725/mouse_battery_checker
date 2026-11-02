from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QSize
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from peripheral_battery.models import DeviceStatus


class DeviceItem(QWidget):
    def __init__(self, status: DeviceStatus, parent=None):
        super().__init__(parent)
        self.status = status
        self.setFixedHeight(34)
        self.setMinimumWidth(72)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(self._tooltip())

    def sizeHint(self) -> QSize:
        return QSize(78, 34)

    def set_status(self, status: DeviceStatus) -> None:
        self.status = status
        self.setToolTip(self._tooltip())
        self.update()

    def _tooltip(self) -> str:
        if self.status.stale:
            return f"{self.status.name}\n{self.status.percent_text}\n最後に取得した値 ({self.status.age_text()})"
        state = "接続中" if self.status.connected else "未接続"
        charge = " / 充電中" if self.status.charging else ""
        return f"{self.status.name}\n{self.status.percent_text}\n{state}{charge}"

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Near-invisible fill so the whole item is hit-testable (see TaskbarBatteryBar.paintEvent).
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        icon_color = QColor(235, 235, 235) if self.status.connected else QColor(130, 130, 130)
        text_color = QColor(248, 248, 248) if self.status.percent is not None else QColor(160, 160, 160)
        if self.status.percent is not None and self.status.percent <= 20:
            text_color = QColor(255, 115, 115)
        if self.status.stale:
            text_color = QColor(160, 160, 160)

        icon_rect = QRectF(5, 7, 19, 19)
        self._draw_mouse(p, icon_rect, icon_color)

        font = QFont("Segoe UI", 10)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(text_color)
        text = self.status.percent_text
        if self.status.charging:
            text += "⚡"
        p.drawText(
            QRectF(29, 0, self.width() - 31, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )

    @staticmethod
    def _draw_mouse(p: QPainter, r: QRectF, color: QColor) -> None:
        pen = QPen(color, 1.7)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        body = QRectF(r.left() + 3, r.top(), r.width() - 6, r.height())
        p.drawRoundedRect(body, body.width() / 2, body.width() / 2)
        mid_x = body.center().x()
        p.drawLine(mid_x, body.top() + 1.5, mid_x, body.top() + 7)
        p.drawRoundedRect(QRectF(mid_x - 1.2, body.top() + 4, 2.4, 4.2), 1.2, 1.2)
