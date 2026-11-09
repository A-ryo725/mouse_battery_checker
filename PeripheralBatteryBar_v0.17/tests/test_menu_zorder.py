"""Right-clicking the bar while the detail panel is open must leave the
context menu in front of the panel, also after the 2 s maintenance tick."""

import sys
import unittest


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class MenuZOrderTests(unittest.TestCase):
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
        self.u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.u.GetWindow.restype = wintypes.HWND
        self.u.GetTopWindow.argtypes = [wintypes.HWND]
        self.u.GetTopWindow.restype = wintypes.HWND

        # Stand-in for Shell_TrayWnd so the test never touches the real taskbar.
        self.fake_taskbar = int(self.u.CreateWindowExW(
            0, "STATIC", "fake taskbar", 0x80000000 | 0x10000000,
            0, 900, 1200, 48, None, None, None, None))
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
        self.u.DestroyWindow(self.fake_taskbar)
        self.app.processEvents()

    def _z_index(self, hwnd: int) -> int:
        """Position in the top-level z-order (0 = frontmost)."""
        GW_HWNDNEXT = 2
        h = self.u.GetTopWindow(None)
        i = 0
        while h:
            if int(h) == hwnd:
                return i
            h = self.u.GetWindow(h, GW_HWNDNEXT)
            i += 1
        self.fail(f"window {hwnd:#x} not found in z-order")

    def test_context_menu_stays_in_front_of_popup(self):
        from PySide6.QtCore import QPoint

        from peripheral_battery.settings import Settings
        from peripheral_battery.ui.main_controller import AppController

        c = AppController(self.app, Settings(), demo=True)
        try:
            c.bar.set_enabled(True)
            c._open_popup()
            self.app.processEvents()
            self.assertTrue(c.popup.isVisible())

            menu = c.bar.context_menu
            c.bar.show_context_menu(QPoint(400, 600))
            self.app.processEvents()
            self.assertTrue(menu.isVisible())
            if c.popup.isVisible():
                self.assertLess(
                    self._z_index(int(menu.winId())),
                    self._z_index(int(c.popup.winId())),
                    "context menu opened behind the detail panel",
                )

            for _ in range(2):  # maintenance timer fires every 2 s
                c._maintenance_tick()
                self.app.processEvents()

            self.assertTrue(menu.isVisible())
            if c.popup.isVisible():
                self.assertLess(
                    self._z_index(int(menu.winId())),
                    self._z_index(int(c.popup.winId())),
                    "context menu went behind the detail panel",
                )
        finally:
            c.bar.context_menu.hide()
            c.popup.hide()
            c.bar.set_enabled(False)
            c.native_events.stop()
            self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
