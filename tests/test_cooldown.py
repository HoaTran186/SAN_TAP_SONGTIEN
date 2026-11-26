import unittest
import time
from src.vision.plate_cooldown import PlateCooldownManager

class TestPlateCooldown(unittest.TestCase):
    def test_cooldown_suppression_and_reacceptance(self):
        """
        Verify that a plate is suppressed within 30s-60s (default 45s)
        and accepted again normally once the cooldown expires.
        """
        cooldown = PlateCooldownManager(cooldown_seconds=45.0)
        plate = "63A-447.73"
        t0 = 1000.0

        # Initially, not on cooldown
        is_cool, rem = cooldown.is_on_cooldown(plate, current_time=t0)
        self.assertFalse(is_cool)
        self.assertEqual(rem, 0.0)

        # Record capture at t0
        cooldown.record_capture(plate, capture_time=t0)

        # At t0 + 15s (within 45s window): MUST be suppressed
        is_cool, rem = cooldown.is_on_cooldown(plate, current_time=t0 + 15.0)
        self.assertTrue(is_cool)
        self.assertAlmostEqual(rem, 30.0, places=1)

        # At t0 + 35s: Still suppressed
        is_cool, rem = cooldown.is_on_cooldown(plate, current_time=t0 + 35.0)
        self.assertTrue(is_cool)
        self.assertAlmostEqual(rem, 10.0, places=1)

        # At t0 + 46s: Expired! Must be accepted again normally
        is_cool, rem = cooldown.is_on_cooldown(plate, current_time=t0 + 46.0)
        self.assertFalse(is_cool)
        self.assertEqual(rem, 0.0)

    def test_plate_normalization(self):
        """Check that '63A-447.73' and '63A44773' share the exact same cooldown."""
        cooldown = PlateCooldownManager(cooldown_seconds=45.0)
        t0 = 2000.0
        cooldown.record_capture("63A-447.73", capture_time=t0)
        
        # Query with stripped punctuation
        is_cool, rem = cooldown.is_on_cooldown("63A44773", current_time=t0 + 10.0)
        self.assertTrue(is_cool)

if __name__ == "__main__":
    unittest.main()
