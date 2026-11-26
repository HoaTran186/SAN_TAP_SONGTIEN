import unittest
from src.vision.plate_cooldown import PlateCooldownManager

class TestPlateCooldown(unittest.TestCase):
    def test_cooldown_suppresses_within_45s_and_reaccepts(self):
        mgr = PlateCooldownManager(cooldown_seconds=45.0)
        plate = "63A-447.73"
        t0 = 1000.0

        # Initial check -> not on cooldown
        is_cool, rem = mgr.is_on_cooldown(plate, current_time=t0)
        self.assertFalse(is_cool)

        # Record scan
        mgr.record_capture(plate, capture_time=t0)

        # Scan at t0 + 15s -> suppressed
        is_cool, rem = mgr.is_on_cooldown(plate, current_time=t0 + 15.0)
        self.assertTrue(is_cool)
        self.assertAlmostEqual(rem, 30.0, places=1)

        # Scan at t0 + 46s -> re-accepted
        is_cool, rem = mgr.is_on_cooldown(plate, current_time=t0 + 46.0)
        self.assertFalse(is_cool)

if __name__ == "__main__":
    unittest.main()
