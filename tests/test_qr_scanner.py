import unittest
import numpy as np
from src.vision.qr_scanner import QRScanner, QRScanResult

class TestQRScanner(unittest.TestCase):
    def setUp(self):
        self.scanner = QRScanner()

    def test_parse_teacher_qr(self):
        """Teacher QR strings and payloads."""
        # Standard prefix
        res1 = self.scanner.parse_payload("GV-01")
        self.assertEqual(res1.role, "TEACHER")
        self.assertEqual(res1.code, "GV-01")

        res2 = self.scanner.parse_payload("GV_00123")
        self.assertEqual(res2.role, "TEACHER")

        # JSON payload
        res3 = self.scanner.parse_payload('{"role": "teacher", "code": "GV-02"}')
        self.assertEqual(res3.role, "TEACHER")
        self.assertEqual(res3.code, "GV-02")

    def test_parse_student_qr(self):
        """Student QR strings and payloads."""
        # Standard prefix
        res1 = self.scanner.parse_payload("HV-101")
        self.assertEqual(res1.role, "STUDENT")
        self.assertEqual(res1.code, "HV-101")

        # JSON payload
        res2 = self.scanner.parse_payload('{"role": "student", "code": "HV-102"}')
        self.assertEqual(res2.role, "STUDENT")
        self.assertEqual(res2.code, "HV-102")

if __name__ == "__main__":
    unittest.main()
