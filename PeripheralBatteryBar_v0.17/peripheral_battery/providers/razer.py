from __future__ import annotations

import logging
import time
from typing import Any

from peripheral_battery.hid_utils import (
    Cancelled,
    check_cancelled,
    device_label,
    find_interfaces,
    open_path,
    wait,
)
from peripheral_battery.models import DeviceStatus
from peripheral_battery.providers.base import BatteryProvider

log = logging.getLogger(__name__)


class RazerBasiliskV3ProProvider(BatteryProvider):
    VID = 0x1532
    VIDS = (0x1532,)
    KEY = "razer_basilisk_v3_pro"
    NAME = "Razer Basilisk V3 Pro"
    SHORT_NAME = "Razer"
    WIRED_PIDS = {0x00AA, 0x00CC, 0x00D6}
    DIRECT_PIDS = {0x00AA, 0x00AB, 0x00CC, 0x00CD, 0x00D6, 0x00D7}
    DOCK_PID = 0x00A4
    TX_MOUSE = 0x1F
    TX_DOCK = 0xFF
    REPORT_LEN = 90

    def read(self, inventory: list[dict[str, Any]]) -> DeviceStatus:
        status = self.new_status("Razer HID feature report")

        dock = find_interfaces(
            inventory, self.VID, [self.DOCK_PID], interface=0, usage_page=0x0001, usage=0x0002
        )
        direct = find_interfaces(
            inventory, self.VID, self.DIRECT_PIDS, interface=0, usage_page=0x0001, usage=0x0002
        )

        errors: list[str] = []

        # v0.15: prefer the physical USB mouse while it is charging.
        # A USB-connected mouse is always charging, so the charging state is
        # not queried separately.
        wired_direct = [d for d in direct if int(d.get("product_id") or 0) in self.WIRED_PIDS]
        for info in wired_direct:
            try:
                level = self._exchange(info["path"], self.TX_MOUSE, 0x07, 0x80, 0x02)
                pid = int(info.get("product_id") or 0)
                status.connected = True
                status.percent = self._percent(level[9])
                status.charging = True
                status.source = "Razer wired USB"
                status.detail = f"USB wired / charging / {device_label(info) or 'Basilisk V3 Pro'} / VID 1532:{pid:04X}"
                return status
            except Cancelled:
                raise
            except Exception as exc:
                errors.append(str(exc))
                log.info("Razer wired query failed on %r: %s", info.get("path"), exc)

        # The user's diagnostic shows only Mouse Dock Pro (1532:00A4). Two
        # compatible dock protocols exist in public implementations, so v0.4
        # tries both read-only paths: classic Dock (tx=FF) and RF-forwarded
        # mouse (tx=1F). Never probe interface 2.
        for info in dock:
            try:
                pct, charging, paired_pid = self._query_via_dock(info["path"])
                status.connected = True
                status.percent = pct
                status.charging = charging
                status.source = "Razer Mouse Dock Pro"
                pid_text = f" / paired PID {paired_pid:04X}" if paired_pid is not None else ""
                status.detail = f"2.4GHz / Razer Mouse Dock Pro / VID 1532:00A4{pid_text}"
                return status
            except Cancelled:
                raise
            except Exception as exc:
                errors.append(str(exc))
                log.warning("Razer dock query failed on %r: %s", info.get("path"), exc)

        # Wired interfaces were already tried above; don't repeat their timeouts.
        for info in (d for d in direct if d not in wired_direct):
            try:
                level = self._exchange(info["path"], self.TX_MOUSE, 0x07, 0x80, 0x02)
                charging = self._exchange(info["path"], self.TX_MOUSE, 0x07, 0x84, 0x02)
                status.connected = True
                status.percent = self._percent(level[9])
                status.charging = int(charging[9]) != 0
                status.source = "Razer direct 2.4GHz"
                status.detail = (
                    f"2.4GHz / {device_label(info) or 'Basilisk receiver'} / "
                    f"VID 1532:{int(info.get('product_id') or 0):04X}"
                )
                return status
            except Cancelled:
                raise
            except Exception as exc:
                errors.append(str(exc))
                log.warning("Razer direct query failed on %r: %s", info.get("path"), exc)

        any_razer = [d for d in inventory if int(d.get("vendor_id") or 0) == self.VID]
        if dock or direct or any_razer:
            status.connected = bool(dock or direct)
            status.detail = "Razer receiver detected; battery query failed"
            if errors:
                status.detail += f" / {errors[-1]}"
        else:
            status.detail = "Razer receiver not identified"
        return status

    def _query_via_dock(self, path: Any) -> tuple[int, bool, int | None]:
        # Classic Mouse Dock Pro path: ask the dock which paired slot is online,
        # then use the dock transaction ID for battery/charging.
        classic_error: Exception | None = None
        try:
            paired = self._exchange(path, self.TX_DOCK, 0x00, 0xBF, 0x50)
            paired_pid = self._first_online_pid(paired)
            if paired_pid is not None:
                level = self._exchange(path, self.TX_DOCK, 0x07, 0x80, 0x02)
                charging = self._exchange(path, self.TX_DOCK, 0x07, 0x84, 0x02)
                return self._percent(level[9]), int(charging[9]) != 0, paired_pid
        except Cancelled:
            raise
        except Exception as exc:
            classic_error = exc
            log.info("Razer classic dock route failed: %s", exc)

        # Newer firmware also supports direct RF forwarding with tx=1F.
        try:
            level = self._exchange(path, self.TX_MOUSE, 0x07, 0x80, 0x02)
            charging = self._exchange(path, self.TX_MOUSE, 0x07, 0x84, 0x02)
            return self._percent(level[9]), int(charging[9]) != 0, None
        except Exception as rf_exc:
            if classic_error is not None:
                raise RuntimeError(f"classic={classic_error}; rf={rf_exc}") from rf_exc
            raise

    @staticmethod
    def _first_online_pid(response: list[int]) -> int | None:
        if len(response) <= 8:
            return None
        data_size = min(int(response[5]), 80, len(response) - 8)
        if data_size <= 0:
            return None
        slot_count = int(response[8])
        for i in range(slot_count):
            off = 9 + i * 3
            if off + 2 >= 8 + data_size or off + 2 >= len(response):
                break
            online = int(response[off]) != 0
            pid = (int(response[off + 1]) << 8) | int(response[off + 2])
            if online and pid != 0xFFFF:
                return pid
        return None

    @staticmethod
    def _percent(raw: int) -> int:
        return max(0, min(100, (int(raw) * 100 + 127) // 255))

    @staticmethod
    def _normalize_feature_response(resp: list[int]) -> list[int]:
        if len(resp) >= 91:
            return resp[1:91]
        if len(resp) >= 90:
            return resp[:90]
        raise RuntimeError(f"short feature response ({len(resp)} bytes)")

    @staticmethod
    def _make_request(tx_id: int, command_class: int, command_id: int, data_size: int) -> bytearray:
        req = bytearray(90)
        req[1] = tx_id
        req[5] = data_size
        req[6] = command_class
        req[7] = command_id
        crc = 0
        for b in req[2:88]:
            crc ^= b
        req[88] = crc
        return req

    def _exchange(self, path: Any, tx_id: int, command_class: int, command_id: int, data_size: int) -> list[int]:
        dev = open_path(path)
        try:
            req = self._make_request(tx_id, command_class, command_id, data_size)
            last = "no response"
            # A few full retries handle a just-waking wireless mouse without
            # repeatedly hammering the device inside a single transaction.
            for _ in range(5):
                check_cancelled()
                sent = dev.send_feature_report(bytes([0x00]) + bytes(req))
                if sent <= 0:
                    last = "send_feature_report failed"
                    continue

                deadline = time.monotonic() + 0.35
                while time.monotonic() < deadline:
                    wait(0.012)
                    resp = self._normalize_feature_response(list(dev.get_feature_report(0x00, 91)))
                    if len(resp) < 90:
                        last = "short response"
                        continue
                    # Public Windows implementation correlates reserved bytes
                    # 2/3 and command class/id; data-size can legitimately vary.
                    if resp[2] != req[2] or resp[3] != req[3] or resp[6] != req[6] or resp[7] != req[7]:
                        last = "response mismatch"
                        continue
                    code = int(resp[0])
                    if code == 0x02:
                        return resp
                    if code in (0x00, 0x01):
                        last = f"pending status 0x{code:02X}"
                        continue
                    last = f"device status 0x{code:02X}"
                    break
                wait(0.01)
            raise RuntimeError(last)
        finally:
            try:
                dev.close()
            except Exception:
                pass
