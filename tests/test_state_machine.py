import unittest
import time
from src.gate.state_machine import GateStateMachine, GateState
from src.vision.plate_cooldown import PlateCooldownManager
from src.database.db_service import db_service

class TestGateStateMachine(unittest.TestCase):
    def setUp(self):
        self.cooldown = PlateCooldownManager(cooldown_seconds=45.0)
        self.sm = GateStateMachine(cooldown_manager=self.cooldown, timeout_seconds=45.0, direction="IN")

    def test_full_correct_sequential_flow(self):
        """
        Flow: Teacher QR -> Student QR -> Vehicle Plate -> Confirmed
        """
        t0 = 5000.0
        # 1. Teacher scans QR
        res_t = self.sm.process_teacher_qr("GV-01", now=t0)
        self.assertTrue(res_t["success"])
        self.assertEqual(self.sm.state, GateState.WAITING_STUDENT)

        # 2. Student scans QR
        res_s = self.sm.process_student_qr("HV-101", now=t0 + 5.0)
        self.assertTrue(res_s["success"])
        self.assertEqual(self.sm.state, GateState.WAITING_PLATE)

        # 3. ANPR Camera scans plate
        res_p = self.sm.process_plate("63A-447.73", cam_id="cam_in", now=t0 + 10.0)
        self.assertTrue(res_p["success"])
        self.assertIn("63A-447.73", res_p["message"])
        
        # State machine resets to IDLE ready for next car
        self.assertEqual(self.sm.state, GateState.IDLE)

    def test_out_of_order_rejection(self):
        """
        If Student scans BEFORE Teacher, system MUST reject with instructions.
        """
        t0 = 6000.0
        res = self.sm.process_student_qr("HV-101", now=t0)
        self.assertFalse(res["success"])
        self.assertIn("Giáo Viên trước", res["message"])
        self.assertEqual(self.sm.state, GateState.IDLE)

    def test_plate_scan_before_qr_rejection(self):
        """
        If plate is detected before QR verification, it must NOT open gate.
        """
        t0 = 7000.0
        res = self.sm.process_plate("63A-447.73", cam_id="cam_in", now=t0)
        self.assertFalse(res["success"])
        self.assertIn("Chưa hoàn tất", res["message"])

    def test_sequence_timeout(self):
        """
        If Teacher scans but Student does not scan within 45s, session resets.
        """
        t0 = 8000.0
        self.sm.process_teacher_qr("GV-01", now=t0)
        self.assertEqual(self.sm.state, GateState.WAITING_STUDENT)

        # Advance 50s
        self.sm.check_timeout(now=t0 + 50.0)
        self.assertEqual(self.sm.state, GateState.IDLE)

if __name__ == "__main__":
    unittest.main()
