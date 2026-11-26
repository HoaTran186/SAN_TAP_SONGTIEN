import unittest
from src.vision.plate_ocr import PlateOCR
from src.vision.plate_detector import PlateDetector

class TestWatermarkAndSyntax(unittest.TestCase):
    def setUp(self):
        self.ocr = PlateOCR()
        self.detector = PlateDetector()

    def test_reject_ipc_watermark(self):
        """Camera OSD watermark 'IPC' must be rejected as invalid plate syntax."""
        self.assertIsNone(self.ocr.format_plate("IPC"))
        self.assertIsNone(self.ocr.format_plate("ZALO0853783912"))
        self.assertIsNone(self.ocr.format_plate("XETAPLAI"))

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
