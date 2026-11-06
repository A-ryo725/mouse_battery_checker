from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path


def app_data_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if root:
        path = Path(root) / "PeripheralBatteryBar"
    else:
        path = Path.home() / ".peripheral_battery_bar"
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_file_path() -> Path:
    return app_data_dir() / "diagnostic.log"


def setup_logging(enabled: bool = False) -> Path:
    """Configure logging. When disabled nothing is written to disk at all."""
    log_path = log_file_path()
    if not enabled:
        logging.basicConfig(handlers=[logging.NullHandler()], force=True)
        logging.disable(logging.CRITICAL)
        return log_path

    logging.disable(logging.NOTSET)
    # Rotate so a long-running resident app can never fill the disk:
    # at most 4 files x 512 KB.
    handler = RotatingFileHandler(
        log_path, maxBytes=512 * 1024, backupCount=3, encoding="utf-8"
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[handler],
        force=True,
    )
    return log_path
