import json
import tempfile
import time
import unittest
from pathlib import Path

from peripheral_battery.battery_manager import STALE_LIMIT_SEC, BatteryManager
from peripheral_battery.hid_utils import find_interfaces
from peripheral_battery.models import DeviceKind, DeviceStatus
from peripheral_battery.providers.attack_shark import (
    CHARGE_FIRST,
    PERCENT_FIRST,
    parse_battery_bytes,
)
from peripheral_battery.providers.base import BatteryProvider
from peripheral_battery.providers.razer import RazerBasiliskV3ProProvider as Razer
from peripheral_battery.settings import Settings, load_settings, save_settings


class R6ParseTests(unittest.TestCase):
    def test_charge_first(self):
        self.assertEqual(parse_battery_bytes(1, 80), (80, True, CHARGE_FIRST))
        self.assertEqual(parse_battery_bytes(0, 55), (55, False, CHARGE_FIRST))

    def test_percent_first(self):
        self.assertEqual(parse_battery_bytes(80, 1), (80, True, PERCENT_FIRST))
        self.assertEqual(parse_battery_bytes(55, 0), (55, False, PERCENT_FIRST))

    def test_ambiguous_uses_learned_order(self):
        # 1% not charging, percent-first firmware: must not become "0% charging".
        self.assertEqual(parse_battery_bytes(1, 0, PERCENT_FIRST), (1, False, None))
        self.assertEqual(parse_battery_bytes(0, 1, CHARGE_FIRST), (1, False, None))

    def test_ambiguous_default_matches_old_behaviour(self):
        self.assertEqual(parse_battery_bytes(1, 0), (0, True, None))

    def test_invalid(self):
        with self.assertRaises(RuntimeError):
            parse_battery_bytes(200, 255)


class RazerTests(unittest.TestCase):
    def test_percent(self):
        self.assertEqual(Razer._percent(0), 0)
        self.assertEqual(Razer._percent(255), 100)
        self.assertEqual(Razer._percent(128), 50)

    def test_request_crc(self):
        req = Razer._make_request(0x1F, 0x07, 0x80, 0x02)
        crc = 0
        for b in req[2:88]:
            crc ^= b
        self.assertEqual(req[88], crc)
        self.assertEqual((req[1], req[5], req[6], req[7]), (0x1F, 2, 7, 0x80))

    def test_first_online_pid(self):
        resp = [0] * 90
        resp[5] = 7
        resp[8] = 2
        resp[9:12] = [0, 0x00, 0xAA]       # slot 0 offline
        resp[12:15] = [1, 0x00, 0xCD]      # slot 1 online
        self.assertEqual(Razer._first_online_pid(resp), 0x00CD)
        self.assertIsNone(Razer._first_online_pid([0] * 5))

    def test_normalize_response(self):
        self.assertEqual(len(Razer._normalize_feature_response([0] * 91)), 90)
        with self.assertRaises(RuntimeError):
            Razer._normalize_feature_response([0] * 10)


class FindInterfacesTests(unittest.TestCase):
    def test_filters(self):
        inv = [
            {"vendor_id": 0x1532, "product_id": 0xAA, "interface_number": 0, "usage_page": 1, "usage": 2},
            {"vendor_id": 0x1532, "product_id": 0xAA, "interface_number": 1, "usage_page": 1, "usage": 6},
            {"vendor_id": 0x373E, "product_id": 0x22, "interface_number": 1, "usage_page": 0xFFA0, "usage": 1},
        ]
        self.assertEqual(len(find_interfaces(inv, 0x1532, [0xAA], interface=0, usage_page=1, usage=2)), 1)
        self.assertEqual(len(find_interfaces(inv, 0x373E, None, min_usage_page=0xFF00)), 1)
        self.assertEqual(find_interfaces(inv, 0x1234), [])


class FakeProvider(BatteryProvider):
    VIDS = (1,)

    def __init__(self):
        self.percent = 50

    def read(self, inventory):
        return DeviceStatus("fake", "Fake", "F", DeviceKind.MOUSE, self.percent, self.percent is not None)


class StaleTests(unittest.TestCase):
    def test_keeps_last_value_then_expires(self):
        prov = FakeProvider()
        mgr = BatteryManager(providers=[prov])
        mgr._inventory_logged = True
        import peripheral_battery.battery_manager as bm
        orig = bm.enumerate_hid
        bm.enumerate_hid = lambda: []
        try:
            first = mgr.refresh()[0]
            self.assertEqual((first.percent, first.stale), (50, False))

            prov.percent = None
            second = mgr.refresh()[0]
            self.assertEqual((second.percent, second.stale, second.connected), (50, True, False))
            self.assertTrue(second.present)

            mgr._last_good["fake"].last_seen = time.time() - STALE_LIMIT_SEC - 5
            third = mgr.refresh()[0]
            self.assertIsNone(third.percent)
            self.assertFalse(third.present)
        finally:
            bm.enumerate_hid = orig


class FailingProvider(BatteryProvider):
    VIDS = (1,)
    KEY = "fake"
    NAME = "Fake"
    SHORT_NAME = "F"

    def __init__(self):
        self.fail = False

    def read(self, inventory):
        if self.fail:
            raise OSError("boom")
        return DeviceStatus("fake", "Fake", "F", DeviceKind.MOUSE, 70, True)


class ProviderErrorTests(unittest.TestCase):
    def setUp(self):
        import peripheral_battery.battery_manager as bm
        self.bm = bm
        self.orig = bm.enumerate_hid
        bm.enumerate_hid = lambda: []

    def tearDown(self):
        self.bm.enumerate_hid = self.orig

    def test_exception_keeps_last_value_under_same_key(self):
        prov = FailingProvider()
        mgr = BatteryManager(providers=[prov])
        mgr._inventory_logged = True
        self.assertEqual(mgr.refresh()[0].percent, 70)
        prov.fail = True
        status = mgr.refresh()[0]
        self.assertEqual((status.key, status.percent, status.stale), ("fake", 70, True))
        self.assertIn("boom", status.detail)

    def test_real_providers_have_keys(self):
        from peripheral_battery.providers import default_providers
        keys = [p.KEY for p in default_providers()]
        self.assertTrue(all(keys))
        self.assertEqual(len(keys), len(set(keys)))

    def test_cancel_stops_refresh(self):
        from peripheral_battery import hid_utils
        mgr = BatteryManager(providers=[FailingProvider()])
        mgr._inventory_logged = True
        hid_utils.cancel_event.set()
        try:
            with self.assertRaises(hid_utils.Cancelled):
                mgr.refresh()
            with self.assertRaises(hid_utils.Cancelled):
                hid_utils.wait(5)  # returns immediately instead of sleeping
        finally:
            hid_utils.cancel_event.clear()


class RazerReadTests(unittest.TestCase):
    def test_failed_wired_interface_is_not_retried_as_direct(self):
        calls = []

        class R(Razer):
            def _exchange(self, path, *args):
                calls.append(path)
                raise RuntimeError("no answer")

        inv = [
            {"vendor_id": 0x1532, "product_id": 0x00AA, "interface_number": 0,
             "usage_page": 1, "usage": 2, "path": b"wired"},
            {"vendor_id": 0x1532, "product_id": 0x00AB, "interface_number": 0,
             "usage_page": 1, "usage": 2, "path": b"wireless"},
        ]
        status = R().read(inv)
        self.assertEqual(calls, [b"wired", b"wireless"])
        self.assertEqual(status.key, "razer_basilisk_v3_pro")
        self.assertIsNone(status.percent)

    def test_wired_reads_level_only(self):
        calls = []

        class R(Razer):
            def _exchange(self, path, tx, cls, cmd, size):
                calls.append(cmd)
                resp = [0] * 90
                resp[9] = 255
                return resp

        inv = [{"vendor_id": 0x1532, "product_id": 0x00AA, "interface_number": 0,
                "usage_page": 1, "usage": 2, "path": b"wired"}]
        status = R().read(inv)
        self.assertEqual(calls, [0x80])
        self.assertEqual((status.percent, status.charging), (100, True))


class R6ParseExtraTests(unittest.TestCase):
    def test_both_bytes_plausible_percent_prefers_first(self):
        self.assertEqual(parse_battery_bytes(50, 60), (50, True, None))


class SettingsTests(unittest.TestCase):
    def test_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "settings.json"
            self.assertEqual(load_settings(path), Settings())
            s = Settings(refresh_interval_sec=300, autostart=True, display_mode="tray")
            save_settings(s, path)
            self.assertEqual(load_settings(path), s)

            path.write_text(json.dumps({"refresh_interval_sec": 1, "display_mode": "x", "bogus": 1}))
            loaded = load_settings(path)
            self.assertEqual(loaded.refresh_interval_sec, 15)
            self.assertEqual(loaded.display_mode, "taskbar")

            path.write_text("{ not json")
            self.assertEqual(load_settings(path), Settings())


if __name__ == "__main__":
    unittest.main()
