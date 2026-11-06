from __future__ import annotations

import argparse
import ctypes
import sys


_instance_mutex = None


def acquire_single_instance() -> bool:
    """Prevent overlapping bars and duplicate HID polling on Windows."""
    global _instance_mutex
    if sys.platform != "win32":
        return True
    from ctypes import wintypes

    # use_last_error makes ctypes capture GetLastError() right after the call,
    # before anything else can overwrite it.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, "Local\\PeripheralBatteryBar_SingleInstance")
    if not handle:
        return True
    _instance_mutex = handle
    ERROR_ALREADY_EXISTS = 183
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                "Peripheral Battery Bar はすでに起動しています。\n古い版を終了してから再度起動してください。",
                "Peripheral Battery Bar",
                0x00000040,
            )
        except Exception:
            pass
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Peripheral Battery Bar")
    parser.add_argument("--demo", action="store_true", help="Show sample battery values without HID access")
    args = parser.parse_args()

    # DPI awareness: Qt 6 already enables Per-Monitor V2 itself; setting it
    # here first only makes Qt log an "access denied" warning.
    if not acquire_single_instance():
        return 0

    from PySide6.QtWidgets import QApplication
    from peripheral_battery.ui.main_controller import AppController

    app = QApplication(sys.argv)
    app.setApplicationName("Peripheral Battery Bar")
    app.setOrganizationName("PeripheralBatteryBar")
    app.setQuitOnLastWindowClosed(False)

    from peripheral_battery.settings import load_settings

    controller = AppController(app, load_settings(), demo=args.demo)
    controller.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
