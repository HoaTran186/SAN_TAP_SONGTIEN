import os
import unittest
from src.utils.cccd_parser import parse_vietnam_cccd_qr, get_lan_ip
from src.database.db_service import DatabaseService


class TestCCCDQRFlow(unittest.TestCase):
    def setUp(self):
        self.test_db_path = "data/test_cccd_flow.db"
        self.db = DatabaseService(db_path=self.test_db_path)
        self.db.clear_all_sessions()

    def tearDown(self):
        if hasattr(self, "db"):
            self.db.clear_all_sessions()
        if os.path.exists(self.test_db_path):
            try:
                os.remove(self.test_db_path)
            except Exception:
                pass

    def test_parse_vietnam_cccd_qr_valid(self):
        raw = "082095001234|312123456|Nguyễn Văn An|15051995|Nam|Phường 5, TP Mỹ Tho, Tiền Giang|10012022"
        res = parse_vietnam_cccd_qr(raw)
        self.assertTrue(res["valid"])
        self.assertEqual(res["cccd"], "082095001234")
        self.assertEqual(res["old_cmnd"], "312123456")
        self.assertEqual(res["full_name"], "Nguyễn Văn An")
        self.assertEqual(res["dob"], "15/05/1995")
        self.assertEqual(res["gender"], "Nam")
        self.assertEqual(res["issue_date"], "10/01/2022")

    def test_parse_vietnam_cccd_qr_without_old_cmnd(self):
        raw = "082201005678||Trần Thị Bình|20102001|Nữ|Châu Thành, Tiền Giang|05052023"
        res = parse_vietnam_cccd_qr(raw)
        self.assertTrue(res["valid"])
        self.assertEqual(res["cccd"], "082201005678")
        self.assertEqual(res["old_cmnd"], "")
        self.assertEqual(res["full_name"], "Trần Thị Bình")
        self.assertEqual(res["dob"], "20/10/2001")

    def test_parse_vietnam_cccd_qr_invalid(self):
        self.assertFalse(parse_vietnam_cccd_qr("")["valid"])
        self.assertFalse(parse_vietnam_cccd_qr("https://example.com")["valid"])
        self.assertFalse(parse_vietnam_cccd_qr("12345||Nguyen Van A")["valid"])

    def test_sequential_teacher_then_student_cccd_scan(self):
        # 1. Xe ô tô vào cổng -> tạo phiên ở trạng thái WAITING_CCCD (chưa tính giờ)
        sess = self.db.record_entry("63A-315.37", camera_id="Cổng Vào")
        uuid = sess["session_uuid"]
        self.assertEqual(sess["cccd_status"], "PENDING")
        self.assertEqual(sess["status"], "WAITING_CCCD")
        self.assertIsNone(sess["timer_started_at"])

        # 1b. Bắt buộc quét Giáo viên trước -> quét Học viên trước phải báo lỗi!
        with self.assertRaises(ValueError):
            self.db.update_session_cccd(
                session_uuid=uuid,
                role="student",
                cccd="082202009999",
                full_name="Lê Minh Học",
            )

        # 2. Bước 1: Quét CCCD Giáo viên -> vẫn chưa bắt đầu tính giờ
        t_parsed = parse_vietnam_cccd_qr("082085001111||Nguyễn Văn Giáo|01021985|Nam|Mỹ Tho, Tiền Giang|01012022")
        after_teacher = self.db.update_session_cccd(
            session_uuid=uuid,
            role="teacher",
            cccd=t_parsed["cccd"],
            full_name=t_parsed["full_name"],
            dob=t_parsed["dob"],
            gender=t_parsed["gender"],
            address=t_parsed["address"],
        )
        self.assertIsNotNone(after_teacher)
        self.assertEqual(after_teacher["cccd_status"], "TEACHER_DONE")
        self.assertEqual(after_teacher["status"], "WAITING_CCCD")
        self.assertIsNone(after_teacher["timer_started_at"])
        self.assertEqual(after_teacher["teacher_cccd"], "082085001111")
        self.assertEqual(after_teacher["teacher_name"], "Nguyễn Văn Giáo")

        # 3. Chống quét trùng CCCD giáo viên cho học viên
        with self.assertRaises(ValueError):
            self.db.update_session_cccd(
                session_uuid=uuid,
                role="student",
                cccd="082085001111",
                full_name="Nguyễn Văn Giáo",
            )

        # 4. Bước 2: Quét CCCD Học viên -> Đủ thông tin -> BẮT ĐẦU TÍNH GIỜ (status = IN_YARD)
        s_parsed = parse_vietnam_cccd_qr("082202009999||Lê Minh Học|12082002|Nam|Gò Công, Tiền Giang|12062023")
        after_student = self.db.update_session_cccd(
            session_uuid=uuid,
            role="student",
            cccd=s_parsed["cccd"],
            full_name=s_parsed["full_name"],
            dob=s_parsed["dob"],
            gender=s_parsed["gender"],
            address=s_parsed["address"],
        )
        self.assertIsNotNone(after_student)
        self.assertEqual(after_student["cccd_status"], "COMPLETED")
        self.assertEqual(after_student["status"], "IN_YARD")
        self.assertIsNotNone(after_student["timer_started_at"])
        self.assertEqual(after_student["student_cccd"], "082202009999")
        self.assertEqual(after_student["student_name"], "Lê Minh Học")

    def test_exit_without_completing_cccd_does_not_charge_time(self):
        sess = self.db.record_entry("63A-447.73", camera_id="Cổng Vào")
        self.assertEqual(sess["status"], "WAITING_CCCD")
        exited = self.db.record_exit("63A-447.73", camera_id="Cổng Ra")
        self.assertEqual(exited["status"], "COMPLETED")
        self.assertEqual(exited["duration_seconds"], 0)
        self.assertEqual(exited["duration_str"], "Chưa quét đủ CCCD")

    def test_get_lan_ip_returns_string(self):
        ip = get_lan_ip()
        self.assertIsInstance(ip, str)
        self.assertGreater(len(ip.split(".")), 3)


if __name__ == "__main__":
    unittest.main()
