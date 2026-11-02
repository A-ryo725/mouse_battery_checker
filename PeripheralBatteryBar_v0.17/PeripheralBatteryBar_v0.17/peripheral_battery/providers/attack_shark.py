from __future__ import annotations

import logging
import time
from typing import Any

from peripheral_battery.hid_utils import device_label, find_interfaces, open_path
from peripheral_battery.models import DeviceKind, DeviceStatus
from peripheral_battery.providers.base import BatteryProvider

log = logging.getLogger(__name__)


CHARGE_FIRST = "charge_first"
PERCENT_FIRST = "percent_first"


def parse_battery_bytes(a: int, b: int, known_order: str | None = None) -> tuple[int, bool, str | None]:
    """Interpret the two battery bytes of an R6 response.

    Firmware variants send either (charging, percent) or (percent, charging).
    A byte above 1 can only be the percentage, which identifies the order.
    When both bytes are 0/1 the order is ambiguous (e.g. 1% vs. charging), so
    the order learned from an earlier unambiguous response is used instead of
    guessing. Returns (percent, charging, order) where order is the order that
    this response proves, or None if it proves nothing.
    """
    if a <= 1 and b <= 1:
        # Both bytes are 0 or 1: ambiguous.
        if known_order == PERCENT_FIRST:
            return a, bool(b), None
        return b, bool(a), None
    if a <= 1 and 0 <= b <= 100:
        return b, bool(a), CHARGE_FIRST
    if b <= 1 and 0 <= a <= 100:
        return a, bool(b), PERCENT_FIRST
    # Remaining firmware variants: fall back to the original conservative rules.
    if 0 <= a <= 100:
        return a, bool(b), None
    if 0 <= b <= 100:
        return b, bool(a), None
    raise RuntimeError(f"R6 invalid battery bytes {a}, {b}")


class AttackSharkR6Provider(BatteryProvider):
    """ATTACK SHARK R6 2.4G battery reader for VID:PID 373E:0022.

    The R6's new protocol uses a 64-byte HID feature payload with report ID 0.
    Battery is a read-only command; no settings are changed.
    """

    VID = 0x373E
    VIDS = (0x373E,)
    WIRED_PID = 0x0021
    WIRELESS_PID = 0x0022
    PIDS = {WIRED_PID, WIRELESS_PID}
    REPORT_ID = 0
    REPORT_DATA_LEN = 64

    def __init__(self) -> None:
        # Learned byte order once a response disambiguates it (see parse_battery_bytes).
        self._order: str | None = None

    def read(self, inventory: list[dict[str, Any]]) -> DeviceStatus:
        status = DeviceStatus(
            key="attack_shark_r6",
            name="ATTACK SHARK R6 SUPERLIGHT",
            short_name="R6",
            kind=DeviceKind.MOUSE,
            source="R6 feature report",
        )

        candidates = find_interfaces(inventory, self.VID, self.PIDS, min_usage_page=0xFF00)

        # On the user's receiver the useful collections are IF1/FFA0, IF1/FFFF,
        # and IF2/FFFF. Try the less generic config-looking collection first.
        def score(d: dict[str, Any]) -> tuple[int, int, int]:
            pid = int(d.get("product_id") or 0)
            up = int(d.get("usage_page") or 0)
            iface = int(d.get("interface_number") if d.get("interface_number") is not None else 99)
            wired = 0 if pid == self.WIRED_PID else 1
            preferred = 0 if (iface == 1 and up == 0xFFA0) else 1 if iface == 1 else 2
            return wired, preferred, iface

        candidates.sort(key=score)
        errors: list[str] = []

        for info in candidates:
            try:
                pct, charging = self._query(info["path"])
                pid = int(info.get("product_id") or 0)
                wired = pid == self.WIRED_PID
                status.connected = True
                status.percent = pct
                status.charging = bool(charging) or wired
                status.source = "R6 wired USB" if wired else "R6 feature report"
                status.detail = (
                    f"{'USB wired / charging' if wired else '2.4GHz'} / "
                    f"{device_label(info) or 'R6'} / VID 373E:{pid:04X} / "
                    f"IF {info.get('interface_number')} UP {int(info.get('usage_page') or 0):04X}"
                )
                return status
            except Exception as exc:
                errors.append(str(exc))
                log.info("R6 candidate failed %r: %s", info.get("path"), exc)

        exact_present = any(
            int(d.get("vendor_id") or 0) == self.VID and int(d.get("product_id") or 0) in self.PIDS
            for d in inventory
        )
        status.connected = exact_present
        status.detail = "R6 receiver detected; battery feature channel did not answer" if exact_present else "R6 receiver not identified"
        if errors:
            status.detail += f" / {errors[-1]}"
        return status

    @staticmethod
    def _buffer(b2: int, b3: int, b4: int = 0, b5: int = 0, b6: int = 0) -> bytearray:
        buf = bytearray(64)
        buf[2] = b2
        buf[3] = b3
        buf[4] = b4
        buf[5] = b5
        buf[6] = b6
        return buf

    @staticmethod
    def _valid_marker(resp: list[int]) -> bool:
        return (len(resp) > 1 and resp[1] == 0xA1) or (len(resp) > 0 and resp[0] == 0xA1)

    def _transact(self, dev: Any, buf: bytearray) -> list[int]:
        if len(buf) != self.REPORT_DATA_LEN:
            raise ValueError("R6 command must be 64 bytes")
        sent = dev.send_feature_report(bytes([self.REPORT_ID]) + bytes(buf))
        if sent <= 0:
            raise RuntimeError("R6 feature write failed")
        time.sleep(0.05)
        last: list[int] = []
        for _ in range(4):
            last = list(dev.get_feature_report(self.REPORT_ID, 65))
            if last:
                log.debug("R6 raw response: %s", " ".join(f"{b:02X}" for b in last[:24]))
            if self._valid_marker(last):
                return last
            time.sleep(0.05)
        raise RuntimeError("R6 response marker 0xA1 not received")

    def _query(self, path: Any) -> tuple[int, bool]:
        dev = open_path(path)
        try:
            # Safe profile read is used only to make sure this is the feature
            # channel before issuing the battery read.
            probe = self._buffer(2, 1, 0, 133)
            self._transact(dev, probe)

            battery = self._buffer(2, 2, 0, 131)
            resp = self._transact(dev, battery)

            if len(resp) > 8 and resp[1] == 0xA1 and resp[4] == 2 and resp[6] == 131:
                a, b = int(resp[7]), int(resp[8])
            elif len(resp) > 7 and resp[0] == 0xA1 and resp[3] == 2 and resp[5] == 131:
                a, b = int(resp[6]), int(resp[7])
            else:
                raise RuntimeError("R6 battery response layout mismatch")

            pct, charging, order = parse_battery_bytes(a, b, self._order)
            if order is not None and order != self._order:
                self._order = order
                log.info("R6 battery byte order: %s", order)
            return pct, charging
        finally:
            try:
                dev.close()
            except Exception:
                pass
