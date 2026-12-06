import unittest
import time
import os
from datetime import datetime, timedelta
from src.tracker.yard_tracker import YardTracker
from src.vision.plate_cooldown import PlateCooldownManager
from src.database.db_service import DatabaseService, format_duration

class TestYardTracker(unittest.TestCase):
    def setUp(self):
        self.test_db_path = "data/test_yard.db"
        self.test_db_service = DatabaseService(db_path=self.test_db_path)
        self.test_db_service.clear_all_sessions()
        self.cooldown_mgr = PlateCooldownManager(cooldown_seconds=45.0)
        self.tracker = YardTracker(cooldown_manager=self.cooldown_mgr, db=self.test_db_service)

    def tearDown(self):
        if hasattr(self, "test_db_service"):
            self.test_db_service.clear_all_sessions()
        if os.path.exists("data/test_yard.db"):
            try:
                os.remove("data/test_yard.db")
            except Exception:
                pass

    def test_duration_formatting(self):
        self.assertEqual(format_duration(45), "1 phút")
        self.assertEqual(format_duration(120), "2 phút")
        self.assertEqual(format_duration(3600), "1 giờ 0 phút")
        self.assertEqual(format_duration(5400), "1 giờ 30 phút")

    def test_entry_and_exit_flow(self):
        now = time.time()
        plate = "63A-315.37"

        # 1. Entry at CAM_IN -> Chờ quét CCCD, CHƯA bắt đầu tính giờ!
        in_res = self.tracker.process_detection(
            plate_number=plate,
            direction="IN",
            overview_img="/recordings/car_in.jpg",
            plate_img="/recordings/plate_in.jpg",
            now=now
        )
        self.assertIsNotNone(in_res)
        self.assertEqual(in_res["direction"], "IN")
        self.assertEqual(in_res["session"]["status"], "WAITING_CCCD")
        self.assertIsNone(in_res["session"]["timer_started_at"])
        self.assertEqual(in_res["active_count"], 0)
        self.assertEqual(self.test_db_service.count_waiting_cccd(), 1)

        sess_uuid = in_res["session"]["session_uuid"]

        # 2. Quét CCCD Giáo viên -> vẫn chưa tính giờ
        t_scan_dt = datetime.fromtimestamp(now + 60)
        after_teacher = self.test_db_service.update_session_cccd(
            session_uuid=sess_uuid,
            role="teacher",
            cccd="082085001111",
            full_name="Nguyễn Văn Giáo",
            scan_time=t_scan_dt
        )
        self.assertEqual(after_teacher["status"], "WAITING_CCCD")
        self.assertIsNone(after_teacher["timer_started_at"])

        # 3. Quét CCCD Học viên sau 5 phút từ lúc vào cổng -> BẮT ĐẦU TÍNH GIỜ!
        s_scan_ts = now + 5 * 60
        after_student = self.test_db_service.update_session_cccd(
            session_uuid=sess_uuid,
            role="student",
            cccd="082202009999",
            full_name="Lê Minh Học",
            scan_time=datetime.fromtimestamp(s_scan_ts)
        )
        self.assertEqual(after_student["status"], "IN_YARD")
        self.assertIsNotNone(after_student["timer_started_at"])
        self.assertEqual(self.test_db_service.count_active_in_yard(), 1)

        # 4. Reset cooldown to simulate vehicle exiting after 45 minutes of timing
        self.cooldown_mgr.reset_cooldown(plate)

        # 5. Exit at CAM_OUT after 45 minutes from timer start (50 min after gate entry)
        exit_time = s_scan_ts + 45 * 60
        out_res = self.tracker.process_detection(
            plate_number=plate,
            direction="OUT",
            overview_img="/recordings/car_out.jpg",
            plate_img="/recordings/plate_out.jpg",
            now=exit_time
        )
        self.assertIsNotNone(out_res)
        self.assertEqual(out_res["direction"], "OUT")
        self.assertEqual(out_res["session"]["status"], "COMPLETED")
        self.assertEqual(out_res["session"]["duration_str"], "45 phút")
        self.assertEqual(out_res["active_count"], 0)

    def test_delete_single_session(self):
        # 1. Create a session (starts in WAITING_CCCD)
        sess = self.test_db_service.record_entry("63A-111.22", camera_id="CAM_IN")
        uuid = sess["session_uuid"]
        self.assertEqual(self.test_db_service.count_waiting_cccd(), 1)

        # 2. Delete it
        deleted = self.test_db_service.delete_session(uuid)
        self.assertIsNotNone(deleted)
        self.assertEqual(deleted["session_uuid"], uuid)
        self.assertEqual(self.test_db_service.count_waiting_cccd(), 0)

        # 3. Deleting non-existent returns None
        self.assertIsNone(self.test_db_service.delete_session("fake-uuid"))

    def test_update_session_and_self_learning(self):
        # 1. Create a session with a misrecognized plate
        sess = self.test_db_service.record_entry(
            "63A-722.12",
            entry_time=datetime(2026, 12, 1, 8, 0, 0),
            camera_id="CAM_IN"
        )
        uuid = sess["session_uuid"]

        # 2. User edits plate to 63A-722.72 and sets exit time 09:30:00
        updated = self.test_db_service.update_session(
            session_uuid=uuid,
            plate_number="63A-722.72",
            in_time="2026-12-01 08:00:00",
            out_time="2026-12-01 09:30:00"
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated["plate_number"], "63A-722.72")
        self.assertEqual(updated["status"], "COMPLETED")
        self.assertEqual(updated["duration_str"], "1 giờ 30 phút")
        self.assertEqual(updated["learned_correction"], "63A-722.12 -> 63A-722.72")

        # 3. Verify self-learning table recorded the correction
        self.assertEqual(self.test_db_service.get_plate_correction("63A-722.12"), "63A-722.72")
        self.assertIn("63A-722.72", self.test_db_service.get_registered_plates())

        # 4. User clears out_time -> status reverts to IN_YARD
        reverted = self.test_db_service.update_session(
            session_uuid=uuid,
            plate_number="63A-722.72",
            in_time="2026-12-01 08:00:00",
            out_time=""
        )
        self.assertEqual(reverted["status"], "IN_YARD")
        self.assertIsNone(reverted["out_time"])

if __name__ == "__main__":
    unittest.main()
