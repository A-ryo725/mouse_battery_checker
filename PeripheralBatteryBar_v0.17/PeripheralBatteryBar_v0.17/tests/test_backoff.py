import unittest


class BackoffTests(unittest.TestCase):
    def test_next_wait(self):
        try:
            from peripheral_battery.ui.main_controller import BatteryThread
        except ImportError:
            self.skipTest("PySide6 not installed")
        self.assertEqual(BatteryThread.next_wait(120, 0), 120)
        self.assertEqual(BatteryThread.next_wait(120, 1), 240)
        self.assertEqual(BatteryThread.next_wait(120, 2), 480)
        self.assertEqual(BatteryThread.next_wait(120, 9), 600)
        self.assertEqual(BatteryThread.next_wait(600, 3), 600)


if __name__ == "__main__":
    unittest.main()
