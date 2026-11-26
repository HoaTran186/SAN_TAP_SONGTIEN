import unittest
from src.vision.plate_ocr import PlateOCR
from src.vision.plate_detector import PlateDetector

class TestWatermarkAndSyntax(unittest.TestCase):
    def setUp(self):
        self.ocr = PlateOCR()
        self.detector = PlateDetector()

    def test_reject_ipc_watermark(self):
        """Camera OSD watermark 'IPC' and noise must be rejected as invalid plate syntax."""
        self.assertIsNone(self.ocr.format_plate("IPC"))
        self.assertIsNone(self.ocr.format_plate("ZALO0853783912"))
        self.assertIsNone(self.ocr.format_plate("XETAPLAI"))

    def test_smart_parse_vietnamese_plates(self):
        """Test multi-part, 2-line, and noisy plate inputs."""
        # 2-line plate with training school noise
        p1 = self.ocr.parse_vietnamese_plate(["TAP LAI", "63A", "31537", "IPC"])
        self.assertEqual(p1, "63A-315.37")

        # 1-line plate
        p2 = self.ocr.parse_vietnamese_plate(["63A-447.73"])
        self.assertEqual(p2, "63A-447.73")

        # 4-digit series
        p3 = self.ocr.parse_vietnamese_plate(["63B", "1234"])
        self.assertEqual(p3, "63B-1234")

        # Leading OCR character confusion (G3A -> 63A)
        p4 = self.ocr.parse_vietnamese_plate(["G3A", "12899"])
        self.assertEqual(p4, "63A-128.99")

    def test_watermark_zone_detection(self):
        """Bounding box in bottom-left corner where IPC watermark resides must be flagged."""
        # Bottom-left corner (x=20, y=900 in 1000x1000 frame)
        in_zone = self.detector.is_in_camera_watermark_zone(
            x=20, y=850, w=100, h=50, frame_w=1000, frame_h=1000
        )
        self.assertTrue(in_zone)

        # Center of bumper (x=450, y=700) -> NOT watermark zone
        center_zone = self.detector.is_in_camera_watermark_zone(
            x=450, y=700, w=150, h=60, frame_w=1000, frame_h=1000
        )
        self.assertFalse(center_zone)

if __name__ == "__main__":
    unittest.main()
