from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QPoint, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon, QWidget

from peripheral_battery import autostart
from peripheral_battery.battery_manager import BatteryManager
from peripheral_battery.hid_utils import Cancelled
from peripheral_battery.hid_utils import cancel_event as hid_cancel_event
from peripheral_battery.logging_utils import setup_logging
from peripheral_battery.models import DeviceKind, DeviceStatus
from peripheral_battery.settings import Settings, save_settings
from peripheral_battery.ui.menu import AppMenu
from peripheral_battery.ui.popup import BatteryPopup
from peripheral_battery.ui.taskbar_bar import TaskbarBatteryBar
from peripheral_battery.ui.tray_icon import BatteryTrayIcon
from peripheral_battery.ui.windows_events import WindowsEventMonitor

log = logging.getLogger(__name__)

MAX_BACKOFF_SEC = 600
# Minimum gap between automatic refreshes triggered by opening the popup.
POPUP_REFRESH_MIN_GAP_SEC = 15
# Consecutive maintenance ticks (2 s each) of failed taskbar attachment before
# the notification-area icon is used automatically.
ATTACH_FAILURE_LIMIT = 5


class BatteryThread(QThread):
    statuses_ready = Signal(list)

    def __init__(self, manager: BatteryManager, interval_getter: Callable[[], int]):
        super().__init__()
        self.manager = manager
        self._interval_getter = interval_getter
        self._running = True
        self._wake = threading.Event()
        self._failures = 0

    def request_refresh(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._running = False
        # Abort in-flight HID retries so shutdown does not wait for timeouts.
        hid_cancel_event.set()
        self._wake.set()

    @staticmethod
    def next_wait(interval: int, failures: int) -> float:
        """Poll less often while nothing answers (asleep / absent devices)."""
        if failures <= 0:
            return float(interval)
        return float(max(interval, min(interval * (2 ** min(failures, 3)), MAX_BACKOFF_SEC)))

    def run(self) -> None:
        while self._running:
            try:
                statuses = self.manager.refresh()
                self.statuses_ready.emit(statuses)
                if any(s.percent is not None and not s.stale for s in statuses):
                    self._failures = 0
                else:
                    self._failures += 1
            except Cancelled:
                break
            except Exception:
                log.exception("Battery refresh failed")
                self._failures += 1

            if not self._running:
                break
            self._wake.wait(self.next_wait(self._interval_getter(), self._failures))
            if self._wake.is_set():
                # A manual refresh means somebody is looking: reset the backoff.
                self._failures = 0
            self._wake.clear()


class AppController:
    def __init__(self, app: QApplication, settings: Settings, demo: bool = False):
        self.app = app
        self.settings = settings
        self.demo = demo
        self.log_path = setup_logging(settings.logging_enabled)
        self.manager = BatteryManager(demo=demo)
        self.bar = TaskbarBatteryBar(settings)
        self.tray = BatteryTrayIcon(settings)
        self.popup = BatteryPopup()
        self.all_statuses: list[DeviceStatus] = []
        self.statuses: list[DeviceStatus] = []
        self.worker = BatteryThread(self.manager, lambda: self.settings.refresh_interval_sec)
        self.worker.statuses_ready.connect(self.on_statuses)
        self._popup_open_pending = False
        self._quitting = False
        self._auto_tray = False
        self._last_refresh_request = 0.0
        self._last_outside_hide = 0.0
        self._mouse_capture_on = False

        # Per-button press target, only used by the optional always-on mouse
        # hook mode (v0.16 behaviour): "bar", "popup", "outside" or None.
        self._press_target: dict[str, str | None] = {"left": None, "right": None}
        self._press_pos: dict[str, QPoint] = {"left": QPoint(), "right": QPoint()}
        self._visibility_sync_pending = False

        self.menus: list[AppMenu] = [self.bar.context_menu, self.tray.menu]
        for menu in self.menus:
            menu.refresh_requested.connect(self.refresh)
            menu.diagnostics_requested.connect(self.open_diagnostics)
            menu.autostart_toggled.connect(self._on_autostart_toggled)
            menu.tray_mode_toggled.connect(self._on_tray_mode_toggled)
            menu.show_absent_toggled.connect(self._on_show_absent_toggled)
            menu.logging_toggled.connect(self._on_logging_toggled)
            menu.interval_selected.connect(self._on_interval_selected)
            menu.quit_requested.connect(self.quit)
            menu.aboutToShow.connect(self._schedule_capture_update)
            menu.aboutToHide.connect(self._schedule_capture_update)

        self.bar.left_clicked.connect(self._on_bar_left_clicked)
        self.tray.clicked.connect(self.toggle_popup)
        self.popup.refresh_requested.connect(self.refresh)
        self.popup.diagnostics_requested.connect(self.open_diagnostics)
        self.popup.popup_hidden.connect(self._schedule_capture_update)

        # One low-frequency safety/maintenance timer. Fullscreen changes are
        # event driven; this only repairs state after Explorer restarts etc.
        self.maintenance_timer = QTimer()
        self.maintenance_timer.setInterval(2000)
        self.maintenance_timer.timeout.connect(self._maintenance_tick)

        self.native_events = WindowsEventMonitor()
        self.native_events.mouse_button.connect(self._on_native_mouse_button)
        self.native_events.window_state_changed.connect(self._on_window_state_event)
        self.native_events.monitor_ready.connect(self._on_native_monitor_ready)
        self.native_events.mouse_hook_state.connect(self._on_mouse_hook_state)

        # Used only if Windows refuses the mouse hook while it is wanted.
        self.pointer_fallback_timer = QTimer()
        self.pointer_fallback_timer.setInterval(40)
        self.pointer_fallback_timer.timeout.connect(self._poll_pointer_fallback)
        self._fallback_left_was_down = False
        self._fallback_right_was_down = False

    # ------------------------------------------------------------------ start

    def start(self) -> None:
        self._init_autostart()
        self._apply_display_mode()
        if self.settings.always_mouse_hook:
            self.native_events.set_mouse_hook(True)
            self._mouse_capture_on = True
        self.worker.start()
        self.native_events.start()
        self.maintenance_timer.start()
        self._sync_fullscreen_visibility()

    def _init_autostart(self) -> None:
        if self.demo:
            return
        s = self.settings
        if not s.autostart_asked:
            if autostart.is_registered():
                # Upgrade from v0.15/v0.16, which registered silently.
                s.autostart = True
            else:
                answer = QMessageBox.question(
                    None,
                    "Peripheral Battery Bar",
                    "Windowsにログインしたとき、自動的に起動しますか?\n"
                    "(あとで右クリックメニューから変更できます)",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                s.autostart = answer == QMessageBox.StandardButton.Yes
            s.autostart_asked = True
            save_settings(s)
        if s.autostart:
            # Also refreshes the path if the app folder was moved. An identical
            # entry is not rewritten, so Windows' own Startup Apps toggle wins.
            autostart.register()

    # --------------------------------------------------------------- settings

    def _save_and_sync(self) -> None:
        save_settings(self.settings)
        for menu in self.menus:
            menu.sync_from(self.settings)

    def _on_autostart_toggled(self, enabled: bool) -> None:
        self.settings.autostart = enabled
        self.settings.autostart_asked = True
        if not self.demo:
            if enabled:
                autostart.register()
            else:
                autostart.unregister()
        self._save_and_sync()

    def _on_tray_mode_toggled(self, enabled: bool) -> None:
        self.settings.display_mode = "tray" if enabled else "taskbar"
        self._auto_tray = False
        self._save_and_sync()
        self._apply_display_mode()

    def _on_show_absent_toggled(self, enabled: bool) -> None:
        self.settings.show_absent_devices = enabled
        self._save_and_sync()
        self._publish_statuses()

    def _on_logging_toggled(self, enabled: bool) -> None:
        self.settings.logging_enabled = enabled
        self.log_path = setup_logging(enabled)
        self._save_and_sync()

    def _on_interval_selected(self, seconds: int) -> None:
        self.settings.refresh_interval_sec = seconds
        self._save_and_sync()
        self.refresh()

    # ---------------------------------------------------------------- display

    def _tray_wanted(self) -> bool:
        if not (self.settings.display_mode == "tray" or self._auto_tray):
            return False
        return QSystemTrayIcon.isSystemTrayAvailable()

    def _apply_display_mode(self) -> None:
        use_tray = self._tray_wanted()
        self.tray.set_visible(use_tray)
        self.bar.set_enabled(not use_tray)
        if not use_tray:
            self.bar.reposition(force_restack=True)
        else:
            self.bar.context_menu.hide()
        if self.popup.isVisible():
            self.place_popup()

    def refresh(self) -> None:
        self._last_refresh_request = time.monotonic()
        self.worker.request_refresh()

    def on_statuses(self, statuses: list[DeviceStatus]) -> None:
        self.all_statuses = statuses
        self._publish_statuses()

    def _publish_statuses(self) -> None:
        statuses = self.all_statuses
        if not self.settings.show_absent_devices:
            statuses = [s for s in statuses if s.present]
        if not statuses and self.all_statuses:
            # Nothing usable: keep a visible placeholder so the bar can still
            # be clicked and the diagnostic menu stays reachable.
            statuses = [
                DeviceStatus("none", "対応デバイス未検出", "--", DeviceKind.MOUSE, detail="マウスが見つかりません")
            ]
        self.statuses = statuses
        now = datetime.now().strftime("%H:%M:%S")
        self.bar.set_statuses(statuses)
        self.tray.set_statuses(statuses)
        self.popup.set_statuses(statuses, now)
        if self.popup.isVisible():
            self.place_popup()

    # ------------------------------------------------------------ mouse input

    @staticmethod
    def _contains_global(widget: QWidget, pos: QPoint) -> bool:
        if not widget.isVisible():
            return False

        # The compact bar is a native child of Shell_TrayWnd, so native screen
        # bounds are the most reliable hit-test.
        if sys.platform == "win32":
            try:
                from peripheral_battery.ui.win_taskbar import window_screen_rect
                rc = window_screen_rect(int(widget.winId()))
                if rc is not None:
                    return rc.left <= pos.x() < rc.right and rc.top <= pos.y() < rc.bottom
            except Exception:
                pass

        local = widget.mapFromGlobal(pos)
        return widget.rect().contains(local)

    @staticmethod
    def _click_movement(start: QPoint, end: QPoint) -> int:
        return abs(end.x() - start.x()) + abs(end.y() - start.y())

    def _on_bar_left_clicked(self) -> None:
        # With the always-on hook the hook path handles bar clicks.
        if self.settings.always_mouse_hook or self._quitting:
            return
        if self._sync_fullscreen_visibility():
            self.toggle_popup()

    def _schedule_capture_update(self) -> None:
        QTimer.singleShot(0, self._update_capture)

    def _update_capture(self) -> None:
        """Install the mouse hook only while the popup or a menu is open."""
        if self.settings.always_mouse_hook or self._quitting:
            return
        want = self.popup.isVisible() or any(m.isVisible() for m in self.menus)
        if want == self._mouse_capture_on:
            return
        self._mouse_capture_on = want
        self.native_events.set_mouse_hook(want)
        if not want:
            self.pointer_fallback_timer.stop()

    def _on_native_monitor_ready(self, window_ok: bool) -> None:
        log.info("Native event monitor: window=%s always_mouse_hook=%s", window_ok, self.settings.always_mouse_hook)

    def _on_mouse_hook_state(self, active: bool, ok: bool) -> None:
        if active and not ok:
            log.warning("Mouse hook refused; using pointer polling while it is needed")
            self.pointer_fallback_timer.start()
        elif not active:
            self.pointer_fallback_timer.stop()

    def _on_window_state_event(self) -> None:
        if self._quitting or self._visibility_sync_pending:
            return
        # Coalesce bursts caused by a resize/F11 transition into one callback.
        self._visibility_sync_pending = True
        QTimer.singleShot(0, self._run_scheduled_visibility_sync)

    def _run_scheduled_visibility_sync(self) -> None:
        self._visibility_sync_pending = False
        self._sync_fullscreen_visibility()

    def _sync_fullscreen_visibility(self) -> bool:
        if self._quitting:
            return False
        visible = self.bar.sync_fullscreen_visibility()
        if not visible:
            self._hide_floating_ui()
            return False
        return True

    def _hide_floating_ui(self) -> None:
        if self.popup.isVisible():
            self.popup.hide()
        for menu in self.menus:
            if menu.isVisible():
                menu.hide()
        for button in self._press_target:
            self._press_target[button] = None

    def _on_native_mouse_button(self, button: str, down: bool, x: int, y: int) -> None:
        if self._quitting or button not in self._press_target:
            return
        if not self._sync_fullscreen_visibility():
            return

        pos = QPoint(x, y)
        legacy = self.settings.always_mouse_hook

        # Close an open menu on a left click outside it. The hook is read-only,
        # so the same click still reaches the window underneath.
        open_menu = next((m for m in self.menus if m.isVisible()), None)
        if open_menu is not None:
            for b in self._press_target:
                self._press_target[b] = None
            if button == "left" and down and not self._contains_global(open_menu, pos):
                open_menu.hide()
            return

        if down:
            self._press_pos[button] = QPoint(pos)
            in_bar = self._contains_global(self.bar, pos)
            in_popup = self._contains_global(self.popup, pos)
            if self.popup.isVisible() and not in_popup and not in_bar:
                self.popup.hide()
                self._last_outside_hide = time.monotonic()
                self._press_target[button] = "outside"
            elif in_bar and legacy:
                self._press_target[button] = "bar"
            elif in_popup:
                self._press_target[button] = "popup"
            else:
                self._press_target[button] = None
            return

        target = self._press_target[button]
        self._press_target[button] = None
        # Bar clicks are handled by Qt itself unless the always-on hook is set.
        if not (legacy and target == "bar"):
            return
        if not self._contains_global(self.bar, pos) or self._click_movement(self._press_pos[button], pos) > 18:
            return
        if button == "left":
            self.toggle_popup()
        else:
            if self.popup.isVisible():
                self.popup.hide()
            QTimer.singleShot(0, lambda p=QPoint(pos): self.bar.show_context_menu(p))

    def _poll_pointer_fallback(self) -> None:
        """Compatibility-only fallback when WH_MOUSE_LL cannot be installed."""
        if self._quitting or sys.platform != "win32":
            return
        try:
            import ctypes
            from PySide6.QtGui import QCursor
            user32 = ctypes.windll.user32
            left = bool(user32.GetAsyncKeyState(0x01) & 0x8000)
            right = bool(user32.GetAsyncKeyState(0x02) & 0x8000)
            pos = QCursor.pos()
            if left != self._fallback_left_was_down:
                self._on_native_mouse_button("left", left, pos.x(), pos.y())
            if right != self._fallback_right_was_down:
                self._on_native_mouse_button("right", right, pos.x(), pos.y())
            self._fallback_left_was_down = left
            self._fallback_right_was_down = right
        except Exception:
            log.exception("Pointer fallback failed")
            self.pointer_fallback_timer.stop()

    # ------------------------------------------------------------------ popup

    def toggle_popup(self) -> None:
        for menu in self.menus:
            if menu.isVisible():
                menu.hide()
        if self.popup.isVisible():
            self.popup.hide()
            return
        if self._popup_open_pending:
            return
        # The press that closed the popup via the outside-click path also
        # produces this click; don't immediately reopen.
        if time.monotonic() - self._last_outside_hide < 0.4:
            return

        self._popup_open_pending = True
        QTimer.singleShot(1, self._open_popup)

    def _open_popup(self) -> None:
        self._popup_open_pending = False
        if self.popup.isVisible():
            return
        if self.statuses:
            self.popup.set_statuses(self.statuses, datetime.now().strftime("%H:%M:%S"))
        self.popup.adjustSize()
        self.place_popup()
        self.popup.show()
        self.popup.raise_()
        self._update_capture()
        # Somebody is looking: make sure the numbers are reasonably fresh.
        if time.monotonic() - self._last_refresh_request > POPUP_REFRESH_MIN_GAP_SEC:
            self.refresh()

    def place_popup(self) -> None:
        # Align the detail panel to the right edge of the monitor, like
        # Windows' own tray flyouts.
        self.popup.adjustSize()
        right_margin = 8
        if self.bar.enabled and self.bar.isVisible():
            from peripheral_battery.ui.win_taskbar import window_screen_rect
            native_geo = window_screen_rect(int(self.bar.winId()))
            screen = self.bar.screen().availableGeometry()
            bar_top = native_geo.top if native_geo is not None else self.bar.mapToGlobal(QPoint(0, 0)).y()
            y = bar_top - self.popup.height() - 8
        else:
            # Tray-icon mode: the work area ends where the taskbar starts.
            screen = self.app.primaryScreen().availableGeometry()
            y = screen.bottom() - self.popup.height() - 8
        x = screen.right() - self.popup.width() - right_margin + 1
        x = max(screen.left() + 8, x)
        y = max(screen.top() + 8, y)
        self.popup.move(x, y)

    # ------------------------------------------------------------ maintenance

    def _maintenance_tick(self) -> None:
        if self._quitting:
            return

        bar_visible = self.bar.keep_alive()

        if (
            not self._auto_tray
            and self.settings.display_mode == "taskbar"
            and self.bar.attach_failures >= ATTACH_FAILURE_LIMIT
            and QSystemTrayIcon.isSystemTrayAvailable()
        ):
            log.warning("Could not attach to the taskbar; switching to the notification-area icon")
            self._auto_tray = True
            self._apply_display_mode()
            return

        if not bar_visible:
            # Fullscreen should suppress every part of this UI.
            self._hide_floating_ui()
            return

        self._update_capture()

        # Reassert floating UI after the bar so it remains visually above it.
        # Order matters: each call moves that window to the front, so an open
        # menu must come after the popup or the popup covers it again.
        from peripheral_battery.ui.win_taskbar import force_above_taskbar

        floating: list[QWidget] = []
        if self.popup.isVisible():
            self.place_popup()
            floating.append(self.popup)
        floating.extend(m for m in self.menus if m.isVisible())
        for widget in floating:
            try:
                force_above_taskbar(int(widget.winId()))
            except Exception:
                pass

    def open_diagnostics(self) -> None:
        if not self.log_path.exists():
            QMessageBox.information(
                None,
                "Peripheral Battery Bar",
                "診断ログはまだありません。\n"
                "メニューの「診断ログを記録」をオンにして、しばらく使うと作成されます。",
            )
            return
        try:
            if sys.platform == "win32":
                os.startfile(str(self.log_path))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(self.log_path)])
            else:
                subprocess.Popen(["xdg-open", str(self.log_path)])
        except Exception:
            log.exception("Could not open diagnostic log")

    def quit(self) -> None:
        self._quitting = True
        self.maintenance_timer.stop()
        self.pointer_fallback_timer.stop()
        self.native_events.stop()
        for menu in self.menus:
            menu.hide()
        self.popup.hide()
        self.bar.hide()
        self.tray.set_visible(False)
        self.worker.stop()
        worker_done = self.worker.wait(4000)
        events_done = self.native_events.wait(1500)
        if not (worker_done and events_done):
            # Destroying a running QThread aborts the process with a fatal
            # error. A HID call blocked inside the driver cannot be
            # interrupted, so exit directly instead of crashing.
            log.warning(
                "Background thread did not stop (battery=%s, events=%s); forcing exit",
                worker_done, events_done,
            )
            logging.shutdown()
            os._exit(0)
        self.app.quit()
