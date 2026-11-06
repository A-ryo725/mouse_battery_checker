from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from peripheral_battery.models import DeviceStatus


class BatteryProvider(ABC):
    # USB vendor IDs handled by this provider; used to limit HID inventory logs.
    VIDS: tuple[int, ...] = ()

    @abstractmethod
    def read(self, inventory: list[dict[str, Any]]) -> DeviceStatus:
        raise NotImplementedError
