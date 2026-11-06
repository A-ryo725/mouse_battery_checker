from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from peripheral_battery.logging_utils import app_data_dir

log = logging.getLogger(__name__)

MIN_INTERVAL = 15
MAX_INTERVAL = 3600
INTERVAL_CHOICES = (60, 120, 300, 600)


@dataclass
class Settings:
    refresh_interval_sec: int = 120
    autostart: bool = False
    # False until the first-run confirmation dialog has been answered.
    autostart_asked: bool = False
    # Write diagnostic.log. Off by default: nothing is written to disk.
    logging_enabled: bool = False
    # Show devices that are not connected / not found as well.
    show_absent_devices: bool = False
    # "taskbar" = attach to the taskbar, "tray" = notification-area icon.
    display_mode: str = "taskbar"
    # Install the global mouse hook permanently (v0.16 behaviour). By default
    # the hook is only active while the popup or menu is open.
    always_mouse_hook: bool = False

    def normalize(self) -> "Settings":
        self.refresh_interval_sec = max(MIN_INTERVAL, min(MAX_INTERVAL, int(self.refresh_interval_sec)))
        if self.display_mode not in ("taskbar", "tray"):
            self.display_mode = "taskbar"
        return self


def settings_path() -> Path:
    return app_data_dir() / "settings.json"


def load_settings(path: Path | None = None) -> Settings:
    path = path or settings_path()
    s = Settings()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        known = {f.name for f in fields(Settings)}
        for k, v in data.items():
            if k in known and type(v) is type(getattr(s, k)):
                setattr(s, k, v)
    except FileNotFoundError:
        pass
    except Exception:
        log.exception("Could not read settings; using defaults")
    return s.normalize()


def save_settings(s: Settings, path: Path | None = None) -> None:
    path = path or settings_path()
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        log.exception("Could not save settings")
