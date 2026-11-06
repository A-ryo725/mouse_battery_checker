from __future__ import annotations

import os
import platform
import sys
import time
from pathlib import Path
from typing import Any

from peripheral_battery.battery_manager import BatteryManager
from peripheral_battery.hid_utils import device_label, enumerate_hid, matches_text, open_path
from peripheral_battery.logging_utils import setup_logging


# v0.7 intentionally targets only the two mice. Keyboard battery support and
# IQUNIX-specific probing were removed completely.
TARGET_VIDS = {0x1532, 0x373E}
TARGET_WORDS = ("razer", "basilisk", "attack", "shark", "r6")


def safe_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def interesting(d: dict[str, Any]) -> bool:
    vid = int(d.get("vendor_id") or 0)
    if vid in TARGET_VIDS:
        return True
    return matches_text(d, TARGET_WORDS)


def main() -> int:
    setup_logging()
    local = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "PeripheralBatteryBar"
    local.mkdir(parents=True, exist_ok=True)
    out = local / "device_report.txt"

    inventory = enumerate_hid()
    lines: list[str] = []
    lines.append("Peripheral Battery Bar v0.7 diagnostic report")
    lines.append(f"Python: {sys.version.split()[0]}")
    lines.append(f"OS: {platform.platform()}")
    lines.append("")
    lines.append("Keyboard battery support is removed. This diagnostic does not target IQUNIX devices.")
    lines.append("")
    lines.append("=== Target mouse HID inventory ===")

    targets = [d for d in inventory if interesting(d)]
    if not targets:
        lines.append("No target-like mouse HID devices were identified.")
    else:
        for i, d in enumerate(targets, 1):
            lines.append(
                f"[{i}] VID={int(d.get('vendor_id') or 0):04X} "
                f"PID={int(d.get('product_id') or 0):04X} "
                f"IF={d.get('interface_number')} "
                f"usage_page={int(d.get('usage_page') or 0):04X} "
                f"usage={int(d.get('usage') or 0):04X} "
                f"manufacturer={safe_text(d.get('manufacturer_string'))!r} "
                f"product={safe_text(d.get('product_string'))!r}"
            )

    lines.append("")
    lines.append("=== Provider results ===")
    try:
        for s in BatteryManager(demo=False).refresh():
            lines.append(
                f"{s.name}: connected={s.connected} percent={s.percent} "
                f"charging={s.charging} source={s.source!r} detail={s.detail!r}"
            )
    except Exception as exc:
        lines.append(f"Provider refresh failed: {type(exc).__name__}: {exc}")

    lines.append("")
    lines.append("=== Passive vendor-report sample (mouse vendor collections only) ===")
    lines.append("Standard keyboard/mouse input collections are NOT sampled.")

    for d in targets:
        up = int(d.get("usage_page") or 0)
        if up < 0xFF00:
            continue
        vid = int(d.get("vendor_id") or 0)
        pid = int(d.get("product_id") or 0)
        label = device_label(d) or "unknown"
        lines.append(f"-- {vid:04X}:{pid:04X} IF={d.get('interface_number')} UP={up:04X} {label}")
        dev = None
        try:
            dev = open_path(d["path"])
            try:
                dev.set_nonblocking(1)
            except Exception:
                pass
            saw = False
            deadline = time.monotonic() + 0.7
            while time.monotonic() < deadline:
                data = dev.read(128)
                if data:
                    saw = True
                    b = bytes(data)
                    lines.append("   " + " ".join(f"{x:02X}" for x in b[:64]))
                time.sleep(0.02)
            if not saw:
                lines.append("   (no passive reports during sample window)")
        except Exception as exc:
            lines.append(f"   open/read failed: {type(exc).__name__}: {exc}")
        finally:
            if dev is not None:
                try:
                    dev.close()
                except Exception:
                    pass

    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
