"""Explorer restart: the bar is a native child of Shell_TrayWnd, so Windows
destroys its HWND together with the old taskbar. The bar must come back on the
new taskbar instead of silently staying invisible (which also kept the
single-instance mutex held, so relaunching reported "already running")."""

import sys
import unittest


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class TaskbarReattachTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from PySide6.QtWidgets import QApplication
        except ImportError:
            raise unittest.SkipTest("PySide6 not installed")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import ctypes
        from ctypes import wintypes

        from peripheral_battery.ui import taskbar_bar, win_taskbar

        self.u = ctypes.windll.user32
        self.u.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        self.u.CreateWindowExW.restype = wintypes.HWND
        self.u.DestroyWindow.argtypes = [wintypes.HWND]
        self.u.GetParent.argtypes = [wintypes.HWND]
        self.u.GetParent.restype = wintypes.HWND
        self.u.IsWindow.argtypes = [wintypes.HWND]

        self.fake_taskbar = 0
        self._patched = []

        def patch(mod, name, value):
            self._patched.append((mod, name, getattr(mod, name)))
            setattr(mod, name, value)

        get_tb = lambda: self.fake_taskbar  # noqa: E731
        patch(win_taskbar, "get_taskbar_hwnd", get_tb)
        patch(taskbar_bar, "get_taskbar_hwnd", get_tb)
        patch(taskbar_bar, "taskbar_overlay_should_be_visible", lambda: True)
        patch(taskbar_bar, "foreground_is_shell_flyout", lambda: False)

    def tearDown(self):
        for mod, name, value in reversed(self._patched):
            setattr(mod, name, value)

    def _make_fake_taskbar(self) -> int:
        WS_POPUP = 0x80000000
        WS_VISIBLE = 0x10000000
        hwnd = self.u.CreateWindowExW(0, "STATIC", "fake taskbar", WS_POPUP | WS_VISIBLE,
                                      0, 0, 800, 48, None, None, None, None)
        self.assertTrue(hwnd)
        return int(hwnd)

    def _parent(self, hwnd: int) -> int:
        return int(self.u.GetParent(hwnd) or 0)

    def test_bar_recovers_after_taskbar_window_is_destroyed(self):
        from peripheral_battery.settings import Settings
        from peripheral_battery.ui.taskbar_bar import TaskbarBatteryBar

        self.fake_taskbar = self._make_fake_taskbar()
        bar = TaskbarBatteryBar(Settings())
        try:
            bar.set_enabled(True)
            self.app.processEvents()
            self.assertEqual(self._parent(int(bar.winId())), self.fake_taskbar)

            # "Explorer restarts": old taskbar (and our child HWND) vanish,
            # a new Shell_TrayWnd appears.
            self.u.DestroyWindow(self.fake_taskbar)
            self.app.processEvents()
            self.fake_taskbar = self._make_fake_taskbar()

            for _ in range(3):  # a few maintenance ticks
                bar.keep_alive()
                self.app.processEvents()

            hwnd = int(bar.winId())
            self.assertTrue(self.u.IsWindow(hwnd), "bar HWND is dead")
            self.assertEqual(self._parent(hwnd), self.fake_taskbar)
            self.assertTrue(self.u.IsWindowVisible(hwnd))
            self.assertEqual(bar.attach_failures, 0)
        finally:
            bar.set_enabled(False)
            bar.deleteLater()
            self.u.DestroyWindow(self.fake_taskbar)
            self.app.processEvents()

    def test_items_and_menu_survive_recreation(self):
        from PySide6.QtCore import QPoint

        from peripheral_battery.models import DeviceKind, DeviceStatus
        from peripheral_battery.settings import Settings
        from peripheral_battery.ui.taskbar_bar import TaskbarBatteryBar

        self.fake_taskbar = self._make_fake_taskbar()
        bar = TaskbarBatteryBar(Settings())
        try:
            bar.set_enabled(True)
            bar.set_statuses([DeviceStatus("m", "Mouse", "M", DeviceKind.MOUSE, percent=50)])
            bar.show_context_menu(QPoint(10, 10))
            self.app.processEvents()
            bar.context_menu.hide()
            self.app.processEvents()

            self.u.DestroyWindow(self.fake_taskbar)
            self.app.processEvents()
            self.fake_taskbar = self._make_fake_taskbar()
            bar.keep_alive()
            self.app.processEvents()

            self.assertEqual(self._parent(int(bar.winId())), self.fake_taskbar)
            self.assertIn("m", bar.items)
            self.assertTrue(bar.items["m"].isVisible())

            bar.show_context_menu(QPoint(10, 10))
            self.app.processEvents()
            self.assertTrue(bar.context_menu.isVisible())
            self.assertTrue(self.u.IsWindow(int(bar.context_menu.winId())))
            bar.context_menu.hide()
        finally:
            bar.set_enabled(False)
            bar.deleteLater()
            self.u.DestroyWindow(self.fake_taskbar)
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
