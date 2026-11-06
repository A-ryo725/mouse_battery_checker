from __future__ import annotations

import logging
import threading
from typing import Any, Iterable

log = logging.getLogger(__name__)

try:
    import hid  # hidapi package
except Exception:  # pragma: no cover - startup diagnostics handles this
    hid = None

# Set when the app is shutting down so slow HID retry loops stop early.
cancel_event = threading.Event()


class Cancelled(RuntimeError):
    """Raised inside a provider when a shutdown was requested."""


def check_cancelled() -> None:
    if cancel_event.is_set():
        raise Cancelled("cancelled")


def wait(seconds: float) -> None:
    """time.sleep() that returns early and raises when shutdown is requested."""
    if cancel_event.wait(seconds):
        raise Cancelled("cancelled")


def enumerate_hid() -> list[dict[str, Any]]:
    if hid is None:
        log.error("hidapi is not available")
        return []
    try:
        devices = list(hid.enumerate())
    except Exception as exc:
        log.exception("HID enumeration failed: %s", exc)
        return []
    return devices


def text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8", errors="replace")
        except Exception:
            return repr(value)
    return str(value)


def device_label(info: dict[str, Any]) -> str:
    return " | ".join(
        part for part in [text(info.get("manufacturer_string")), text(info.get("product_string"))] if part
    )


def log_inventory(devices: Iterable[dict[str, Any]]) -> None:
    log.info("===== HID inventory =====")
    for d in devices:
        log.info(
            "VID=%04X PID=%04X IF=%s usage_page=%04X usage=%04X manufacturer=%r product=%r serial=%r path=%r",
            int(d.get("vendor_id") or 0),
            int(d.get("product_id") or 0),
            d.get("interface_number"),
            int(d.get("usage_page") or 0),
            int(d.get("usage") or 0),
            text(d.get("manufacturer_string")),
            text(d.get("product_string")),
            text(d.get("serial_number")),
            d.get("path"),
        )
    log.info("===== end HID inventory =====")


def open_path(path: Any):
    if hid is None:
        raise RuntimeError("hidapi is not installed")
    dev = hid.device()
    dev.open_path(path)
    return dev


def matches_text(info: dict[str, Any], needles: tuple[str, ...]) -> bool:
    hay = (device_label(info) + " " + text(info.get("serial_number"))).lower()
    return any(n.lower() in hay for n in needles)


def find_interfaces(
    inventory: Iterable[dict[str, Any]],
    vendor_id: int,
    product_ids: Iterable[int] | None = None,
    *,
    interface: int | None = None,
    usage_page: int | None = None,
    usage: int | None = None,
    min_usage_page: int | None = None,
) -> list[dict[str, Any]]:
    """Filter HID enumeration entries by VID/PID/interface/usage."""
    pids = set(product_ids) if product_ids is not None else None
    result = []
    for d in inventory:
        if int(d.get("vendor_id") or 0) != vendor_id:
            continue
        if pids is not None and int(d.get("product_id") or 0) not in pids:
            continue
        if interface is not None:
            iface = d.get("interface_number")
            if int(iface if iface is not None else -1) != interface:
                continue
        up = int(d.get("usage_page") or 0)
        if usage_page is not None and up != usage_page:
            continue
        if min_usage_page is not None and up < min_usage_page:
            continue
        if usage is not None and int(d.get("usage") or 0) != usage:
            continue
        result.append(d)
    return result
