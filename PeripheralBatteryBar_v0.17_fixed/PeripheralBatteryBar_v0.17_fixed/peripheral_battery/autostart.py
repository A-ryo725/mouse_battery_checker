from __future__ import annotations

import logging
import sys
from pathlib import Path

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PeripheralBatteryBar"


def startup_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'

    script = Path(__file__).resolve().parents[1] / "app.py"
    # Prefer pythonw.exe so no console window appears at login.
    python = Path(sys.executable)
    pythonw = python.with_name("pythonw.exe")
    launcher = pythonw if pythonw.exists() else python
    return f'"{launcher}" "{script}"'


def current_command() -> str | None:
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, RUN_NAME)
            return str(value)
    except OSError:
        return None


def is_registered() -> bool:
    return current_command() is not None


def register() -> None:
    """Register (or update the path of) the autostart entry."""
    if sys.platform != "win32":
        return
    try:
        import winreg

        desired = startup_command()
        if current_command() == desired:
            return
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, desired)
        log.info("Registered Windows autostart: %s", desired)
    except Exception:
        log.exception("Could not register Windows autostart")


def unregister() -> None:
    if sys.platform != "win32":
        return
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, RUN_NAME)
        log.info("Removed Windows autostart")
    except OSError:
        pass
    except Exception:
        log.exception("Could not remove Windows autostart")
