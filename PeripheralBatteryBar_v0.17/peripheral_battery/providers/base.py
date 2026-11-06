from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from peripheral_battery.models import DeviceKind, DeviceStatus


class BatteryProvider(ABC):
    # USB vendor IDs handled by this provider; used to limit HID inventory logs.
    VIDS: tuple[int, ...] = ()
    # Stable identity of the device this provider reports. KEY must match the
    # DeviceStatus.key returned by read() so stale values carry over.
    KEY: str = ""
    NAME: str = ""
    SHORT_NAME: str = ""

    def new_status(self, source: str = "") -> DeviceStatus:
        return DeviceStatus(
            key=self.KEY or self.__class__.__name__,
            name=self.NAME or self.__class__.__name__,
            short_name=self.SHORT_NAME or "?",
            kind=DeviceKind.MOUSE,
            source=source,
        )

    @abstractmethod
    def read(self, inventory: list[dict[str, Any]]) -> DeviceStatus:
        raise NotImplementedError
