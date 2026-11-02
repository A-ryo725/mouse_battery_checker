from __future__ import annotations

from peripheral_battery.providers.attack_shark import AttackSharkR6Provider
from peripheral_battery.providers.base import BatteryProvider
from peripheral_battery.providers.razer import RazerBasiliskV3ProProvider

# To support another mouse, add a BatteryProvider subclass and list it here.
PROVIDER_CLASSES: tuple[type[BatteryProvider], ...] = (
    RazerBasiliskV3ProProvider,
    AttackSharkR6Provider,
)


def default_providers() -> list[BatteryProvider]:
    return [cls() for cls in PROVIDER_CLASSES]
