from __future__ import annotations

import dataclasses
import logging
import time
from typing import Any

from peripheral_battery.hid_utils import Cancelled, check_cancelled, enumerate_hid, log_inventory
from peripheral_battery.models import DeviceKind, DeviceStatus
from peripheral_battery.providers import default_providers
from peripheral_battery.providers.base import BatteryProvider

log = logging.getLogger(__name__)

# A wireless mouse may be asleep and not answer. Keep showing the last good
# value (marked stale) for this long before falling back to "--%".
STALE_LIMIT_SEC = 30 * 60


class BatteryManager:
    def __init__(self, demo: bool = False, providers: list[BatteryProvider] | None = None):
        self.demo = demo
        self.providers = providers if providers is not None else default_providers()
        self._inventory_logged = False
        self._last_good: dict[str, DeviceStatus] = {}

    def refresh(self) -> list[DeviceStatus]:
        if self.demo:
            return self._demo_statuses()

        inventory: list[dict[str, Any]] = enumerate_hid()
        if not self._inventory_logged:
            # Log only the vendors that a provider handles.
            vids = {vid for p in self.providers for vid in p.VIDS}
            log_inventory([d for d in inventory if int(d.get("vendor_id") or 0) in vids])
            self._inventory_logged = True

        result: list[DeviceStatus] = []
        for provider in self.providers:
            check_cancelled()
            try:
                status = provider.read(inventory)
            except Cancelled:
                raise
            except Exception as exc:
                log.exception("Provider %s failed", provider.__class__.__name__)
                # Use the provider's own key so the last good value is kept.
                status = provider.new_status("error")
                status.detail = str(exc)
            result.append(self._apply_stale(status))
        return result

    def _apply_stale(self, status: DeviceStatus, now: float | None = None) -> DeviceStatus:
        now = time.time() if now is None else now
        if status.percent is not None:
            status.last_seen = now
            status.stale = False
            self._last_good[status.key] = dataclasses.replace(status)
            return status

        last = self._last_good.get(status.key)
        if last is None or last.last_seen is None or now - last.last_seen > STALE_LIMIT_SEC:
            return status

        detail = "最後に取得した値を表示中"
        if status.detail:
            detail += f" / {status.detail}"
        return dataclasses.replace(
            last,
            connected=False,
            charging=False,
            stale=True,
            source=status.source or last.source,
            detail=detail,
        )

    @staticmethod
    def _demo_statuses() -> list[DeviceStatus]:
        return [
            DeviceStatus(
                "razer_basilisk_v3_pro", "Razer Basilisk V3 Pro", "Razer", DeviceKind.MOUSE,
                59, True, False, "demo", "2.4GHz / connected",
            ),
            DeviceStatus(
                "attack_shark_r6", "ATTACK SHARK R6 SUPERLIGHT", "R6", DeviceKind.MOUSE,
                97, True, False, "demo", "2.4GHz / connected",
            ),
        ]
