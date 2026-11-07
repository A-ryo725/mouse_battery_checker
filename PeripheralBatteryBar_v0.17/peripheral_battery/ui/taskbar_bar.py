from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QContextMenuEvent, QMouseEvent, QPainter
from PySide6.QtWidgets import QHBoxLayout, QWidget

from peripheral_battery.models import DeviceStatus
from peripheral_battery.settings import Settings
from peripheral_battery.ui.menu import AppMenu
from peripheral_battery.ui.widgets import DeviceItem
from peripheral_battery.ui.win_taskbar import (
    attach_to_taskbar,
    desired_bar_position,
    force_above_taskbar,
    foreground_is_shell_flyout,
    get_taskbar_hwnd,
    native_window_exists,
    position_attached_bar,
    taskbar_overlay_should_be_visible,
)


class TaskbarBatteryBar(QWidget):
    left_clicked = Signal()

    def __init__(self, settings: Settings):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setObjectName("bar")
        self.items: dict[str, DeviceItem] = {}
        self._last_position: tuple[int, int] | None = None
        # Fullscreen state is applied immediately when Windows reports a
        # foreground/window-geometry event. A slow safety timer only verifies
        # state in case an application does not emit the expected event.
        self._hidden_for_fullscreen = False
        # False while the notification-area icon is used instead of the bar.
        self._enabled = True
        # Consecutive reposition() calls where Explorer exists but attaching failed.
        self.attach_failures = 0
        self._press_pos: QPoint | None = None

        self.layout = QHBoxLayout(self)
        self.layout.setContentsMargins(4, 2, 4, 2)
        self.layout.setSpacing(2)
        self.setFixedHeight(38)
        # No stylesheet background: paintEvent() deliberately draws a nearly
        # transparent fill so the bar blends into the taskbar.

        # One persistent menu. Windows 11 can intermittently lose the native
        # context-menu event for taskbar overlays, so AppController can also call
        # show_context_menu() after detecting the physical right-button release.
        self.context_menu = AppMenu(settings, self)
        self.context_menu.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.context_menu.aboutToHide.connect(self._context_menu_hidden)

    def set_enabled(self, enabled: bool) -> None:
        """Switch between taskbar-bar mode and tray-icon mode."""
        self._enabled = enabled
        if not enabled:
            self.context_menu.hide()
            self.hide()
        else:
            self._hidden_for_fullscreen = False
            self._last_position = None
            self.show()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # v0.14: become a native child of Explorer's taskbar instead of a
        # separate TOPMOST overlay. This avoids disappearing beneath Windows
        # 11 Quick Settings / Control Center.
        attach_to_taskbar(int(self.winId()))
        self.reposition(force_restack=True)

    def set_statuses(self, statuses: list[DeviceStatus]) -> None:
        active_keys = {s.key for s in statuses}
        for key in list(self.items):
            if key not in active_keys:
                item = self.items.pop(key)
                self.layout.removeWidget(item)
                item.deleteLater()

        for s in statuses:
            item = self.items.get(s.key)
            if item is None:
                item = DeviceItem(s, self)
                self.items[s.key] = item
                self.layout.addWidget(item)
            else:
                item.set_status(s)
        old_size = self.size()
        self.adjustSize()
        if self.size() != old_size:
            self._last_position = None
        self.reposition()

    def sync_fullscreen_visibility(self) -> bool:
        """Apply fullscreen/taskbar visibility immediately.

        This method intentionally has no debounce. In v0.11 it is normally
        called by native Windows events, so fullscreen transitions stay fast
        without continuous high-frequency polling.
        """
        if not self._enabled:
            return True
        should_show = taskbar_overlay_should_be_visible()
        if not should_show:
            if not self._hidden_for_fullscreen:
                self._hidden_for_fullscreen = True
                if self.isVisible():
                    self.hide()
            return False

        if self._hidden_for_fullscreen:
            self._hidden_for_fullscreen = False
            self._last_position = None
            if not self.isVisible():
                self.show()
            self.reposition(force_restack=True)
        elif foreground_is_shell_flyout():
            # Quick Settings / notification center can temporarily insert a
            # topmost shell surface above taskbar overlays.  Reassert our
            # z-order once when the flyout becomes foreground, without any
            # high-frequency polling.
            self.reposition(force_restack=True)
        return True

    def reposition(self, force_visible: bool = False, force_restack: bool = False) -> None:
        # force_visible is retained for API compatibility, but true fullscreen
        # always wins. Floating menus/panels should never keep the taskbar bar
        # visible over a fullscreen video or game.
        if not self._enabled or self._hidden_for_fullscreen:
            return
        if not self.isVisible():
            return
        if self._recreate_if_destroyed():
            # show() in the recreation already attached and positioned it.
            return

        hwnd = int(self.winId())
        attached = attach_to_taskbar(hwnd)
        if attached:
            self.attach_failures = 0
            # Native child coordinates are relative to Shell_TrayWnd, so use
            # Win32 positioning rather than QWidget.move(screen coordinates).
            pos = position_attached_bar(hwnd, self.width(), self.height())
            if pos is not None:
                self._last_position = pos
            if force_restack:
                force_above_taskbar(hwnd)
            return

        # Explorer may be restarting (no taskbar window) or refuses the
        # attachment. Fall back to the floating overlay in the meantime.
        if get_taskbar_hwnd():
            self.attach_failures += 1
        pos = desired_bar_position(self.width(), self.height())
        if pos != self._last_position:
            self.move(*pos)
            self._last_position = pos
        if force_restack:
            force_above_taskbar(hwnd)

    def _recreate_if_destroyed(self) -> bool:
        """Rebuild the native window after Explorer destroyed it.

        The bar is a native child of Shell_TrayWnd, so when Explorer restarts
        (which Windows 11 often does shortly after sign-in) Windows destroys
        our HWND together with the old taskbar. Qt keeps the dead handle and
        still reports the widget as visible, so re-attaching it can never
        succeed: the app kept running with nothing on screen.
        """
        if not self.testAttribute(Qt.WidgetAttribute.WA_WState_Created):
            return False
        if native_window_exists(int(self.winId())):
            return False
        # The context menu's window may have been owned by the dead HWND too.
        menu_created = self.context_menu.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
        if menu_created and not native_window_exists(int(self.context_menu.winId())):
            self.context_menu.hide()
            self.context_menu.destroy()
        self.hide()
        self.destroy()
        self._last_position = None
        self.attach_failures = 0
        self.show()  # creates a new HWND; showEvent attaches it to the new taskbar
        return True

    def keep_alive(self) -> bool:
        """Synchronize fullscreen visibility, position and Explorer stacking."""
        if not self._enabled:
            return True
        if not self.sync_fullscreen_visibility():
            return False

        if not self.isVisible():
            self.show()

        self.reposition(force_restack=True)
        return True

    def show_context_menu(self, global_pos: QPoint) -> None:
        if not self._enabled or self.context_menu.isVisible() or self._hidden_for_fullscreen or not self.isVisible():
            return
        self.reposition(force_visible=True, force_restack=True)
        self.context_menu.popup(global_pos)
        self.context_menu.raise_()

    def _context_menu_hidden(self) -> None:
        # Explorer may repaint the taskbar after a menu closes. Reassert our
        # position once, rather than repeatedly restacking on a timer.
        self.reposition(force_visible=True, force_restack=True)

    def paintEvent(self, event) -> None:
        # The bar background is transparent, and Windows lets mouse input fall
        # through fully transparent pixels of a layered window. Paint an almost
        # invisible (alpha 1) fill so the WHOLE bar area is clickable, not just
        # the icon and digits.
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))
        p.end()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.globalPosition().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._press_pos is not None:
            moved = (event.globalPosition().toPoint() - self._press_pos).manhattanLength()
            self._press_pos = None
            if moved <= 18:
                self.left_clicked.emit()
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        # Fast path when Qt receives the event. The controller has an independent
        # right-button polling fallback, so either route can open the same menu.
        self.show_context_menu(event.globalPos())
        event.accept()
