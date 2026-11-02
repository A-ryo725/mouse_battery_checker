from __future__ import annotations

import time
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class DeviceKind(str, Enum):
    MOUSE = "mouse"


@dataclass(slots=True)
class DeviceStatus:
    key: str
    name: str
    short_name: str
    kind: DeviceKind
    percent: Optional[int] = None
    connected: bool = False
    charging: bool = False
    source: str = ""
    detail: str = ""
    # True when percent is the last successfully read value, not a fresh one.
    stale: bool = False
    # time.time() of the last successful read of percent.
    last_seen: Optional[float] = None

    @property
    def percent_text(self) -> str:
        if self.percent is None:
            return "--%"
        return f"{max(0, min(100, int(self.percent)))}%"

    @property
    def present(self) -> bool:
        """True if the device is, or was recently, usable."""
        return self.connected or self.percent is not None

    def age_text(self, now: Optional[float] = None) -> str:
        if self.last_seen is None:
            return ""
        seconds = max(0, int((now if now is not None else time.time()) - self.last_seen))
        if seconds < 90:
            return "たった今"
        return f"{seconds // 60}分前"
