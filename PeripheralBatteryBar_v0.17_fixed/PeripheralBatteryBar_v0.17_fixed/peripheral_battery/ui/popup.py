from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from peripheral_battery.models import DeviceStatus
from peripheral_battery.ui.win_taskbar import force_above_taskbar


class DeviceRow(QWidget):
    def __init__(self, status: DeviceStatus, parent=None):
        super().__init__(parent)
        self.status = status
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 7, 0, 7)
        root.setSpacing(5)

        top = QHBoxLayout()
        self.icon = QLabel("●")
        self.icon.setFixedWidth(24)
        self.name = QLabel()
        self.name.setObjectName("deviceName")
        self.percent = QLabel()
        self.percent.setObjectName("percent")
        top.addWidget(self.icon)
        top.addWidget(self.name, 1)
        top.addWidget(self.percent)
        root.addLayout(top)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.setFixedHeight(8)
        root.addWidget(self.progress)

        bottom = QHBoxLayout()
        self.state = QLabel()
        self.state.setObjectName("secondary")
        self.source = QLabel()
        self.source.setObjectName("secondary")
        self.source.setAlignment(Qt.AlignmentFlag.AlignRight)
        bottom.addWidget(self.state)
        bottom.addStretch(1)
        bottom.addWidget(self.source)
        root.addLayout(bottom)
        self.update_status(status)

    def update_status(self, status: DeviceStatus) -> None:
        self.status = status
        self.icon.setText("◉")
        self.name.setText(status.name)
        self.percent.setText(status.percent_text)
        self.progress.setValue(status.percent if status.percent is not None else 0)
        if status.stale:
            self.state.setText(f"最後に取得した値 ({status.age_text()})")
        elif not status.connected:
            self.state.setText("未接続")
        elif status.charging:
            self.state.setText("接続中・充電中")
        else:
            self.state.setText("接続中")
        self.source.setText(status.detail or status.source)


class BatteryPopup(QFrame):
    refresh_requested = Signal()
    diagnostics_requested = Signal()
    popup_hidden = Signal()

    def __init__(self, parent=None):
        # v0.6 deliberately does NOT use Qt.Popup. Qt.Popup grabs/activates in a
        # way that can race with Explorer's taskbar and was the source of many
        # intermittent open/close failures. This is a no-focus Tool window;
        # AppController closes it by observing a physical click outside it.
        super().__init__(
            parent,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setObjectName("popup")
        self.setFixedWidth(440)
        self.rows: dict[str, DeviceRow] = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = QFrame()
        panel.setObjectName("panel")
        outer.addWidget(panel)

        layout = QVBoxLayout(panel)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(4)

        header = QHBoxLayout()
        title = QLabel("PERIPHERAL BATTERY")
        title.setObjectName("title")
        header.addWidget(title)
        header.addStretch(1)
        self.refresh_button = QPushButton("更新")
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        header.addWidget(self.refresh_button)
        layout.addLayout(header)

        self.rows_host = QVBoxLayout()
        self.rows_host.setSpacing(0)
        layout.addLayout(self.rows_host)

        footer = QHBoxLayout()
        self.updated = QLabel("最終更新: --")
        self.updated.setObjectName("secondary")
        diag = QPushButton("診断ログ")
        diag.clicked.connect(self.diagnostics_requested.emit)
        footer.addWidget(self.updated)
        footer.addStretch(1)
        footer.addWidget(diag)
        layout.addLayout(footer)

        self.setStyleSheet("""
            QFrame#panel {
                background: rgba(31, 31, 31, 248);
                border: 1px solid rgba(255,255,255,28);
                border-radius: 14px;
            }
            QLabel { color: #f4f4f4; font-family: 'Segoe UI'; font-size: 13px; }
            QLabel#title { font-size: 17px; font-weight: 700; }
            QLabel#deviceName { font-size: 14px; font-weight: 600; }
            QLabel#percent { font-size: 18px; font-weight: 700; }
            QLabel#secondary { color: #a9a9a9; font-size: 11px; }
            QProgressBar {
                background: #414141;
                border: none;
                border-radius: 4px;
            }
            QProgressBar::chunk {
                background: #65c89c;
                border-radius: 4px;
            }
            QPushButton {
                color: #e8e8e8;
                background: rgba(255,255,255,18);
                border: 1px solid rgba(255,255,255,25);
                border-radius: 6px;
                padding: 4px 10px;
                font-family: 'Segoe UI';
            }
            QPushButton:hover { background: rgba(255,255,255,32); }
        """)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        force_above_taskbar(int(self.winId()))

    def set_statuses(self, statuses: list[DeviceStatus], updated_text: str) -> None:
        active = {s.key for s in statuses}
        for key in list(self.rows):
            if key not in active:
                row = self.rows.pop(key)
                self.rows_host.removeWidget(row)
                row.deleteLater()
        for s in statuses:
            row = self.rows.get(s.key)
            if row is None:
                row = DeviceRow(s)
                self.rows[s.key] = row
                self.rows_host.addWidget(row)
            else:
                row.update_status(s)
        self.updated.setText(f"最終更新: {updated_text}")

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self.popup_hidden.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)
