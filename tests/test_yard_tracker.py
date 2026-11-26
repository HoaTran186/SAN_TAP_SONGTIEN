import unittest
from datetime import datetime
from src.database.db_service import db_service, format_duration
from src.tracker.yard_tracker import YardTracker
from src.vision.plate_cooldown import PlateCooldownManager

class TestYardTracker(unittest.TestCase):
    def setUp(self):
        self.cooldown = PlateCooldownManager(cooldown_seconds=45.0)
        self.tracker = YardTracker(cooldown_manager=self.cooldown)

    def test_duration_formatting(self):
        self.assertEqual(format_duration(45), "45 giây")
        self.assertEqual(format_duration(300), "5 phút")
        self.assertEqual(format_duration(3900), "1 giờ 5 phút")

    def test_entry_and_exit_flow(self):
        plate = "63A-999.88"
        t_in = 10000.0
        t_out = 10000.0 + 3600.0  # 1 hour later

        # Vehicle enters
        res_in = self.tracker.process_detection(
            plate_number=plate,
            direction="IN",
            overview_img="/recordings/in_overview.jpg",
            plate_img="/recordings/in_plate.jpg",
            now=t_in
        )
        self.assertIsNotNone(res_in)
        self.assertEqual(res_in["direction"], "IN")
        self.assertEqual(res_in["session"]["status"], "IN_YARD")

        # Vehicle exits 1 hour later
        res_out = self.tracker.process_detection(
            plate_number=plate,
            direction="OUT",
            overview_img="/recordings/out_overview.jpg",
            plate_img="/recordings/out_plate.jpg",
            now=t_out
        )
        self.assertIsNotNone(res_out)
        self.assertEqual(res_out["direction"], "OUT")
        self.assertEqual(res_out["session"]["status"], "COMPLETED")
        self.assertEqual(res_out["session"]["duration_seconds"], 3600)
        self.assertIn("1 giờ", res_out["session"]["duration_str"])

if __name__ == "__main__":
    unittest.main()
