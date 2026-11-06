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

    def test_manual_refresh_resets_backoff(self):
        try:
            from peripheral_battery.ui.main_controller import BatteryThread
        except ImportError:
            self.skipTest("PySide6 not installed")

        class NoAnswer:
            def __init__(self):
                self.calls = 0

            def refresh(self):
                self.calls += 1
                return []

        mgr = NoAnswer()
        t = BatteryThread(mgr, lambda: 3600)
        # Run the loop body twice on this thread: the first pass counts a
        # failure, the pre-set wake event then resets it, and stop() ends it.
        t._wake.set()
        orig_refresh = mgr.refresh

        def refresh_then_stop():
            result = orig_refresh()
            if mgr.calls >= 2:
                t._running = False
            return result

        mgr.refresh = refresh_then_stop
        t.run()
        self.assertEqual(mgr.calls, 2)
        self.assertEqual(t._failures, 1)  # reset to 0 by the wake, then +1


if __name__ == "__main__":
    unittest.main()
