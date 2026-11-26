import unittest
import cv2
from src.vision.plate_detector import PlateDetector

class TestDecalRejection(unittest.TestCase):
    def setUp(self):
        self.detector = PlateDetector()

    def test_reject_windshield_zalo_decal(self):
        """
        Verify that window decals and phone numbers (Zalo: 0853.783.912)
        on tinted glass are completely rejected and NOT flagged as license plates.
        """
        decal_img = cv2.imread("tests/data/decal_plate.jpg")
        self.assertIsNotNone(decal_img, "Test image decal_plate.jpg must exist")

        valid, reason = self.detector.is_valid_plate_region(decal_img)
        self.assertFalse(valid, f"Decal should be rejected, but passed with reason: {reason}")
        self.assertIn("decal/dark background", reason)

    def test_accept_genuine_license_plate(self):
        """
        Verify that a genuine license plate (white background, standard ratio) is accepted.
        """
        plate_img = cv2.imread("tests/data/44773_plate.jpg")
        self.assertIsNotNone(plate_img, "Test image 44773_plate.jpg must exist")

        valid, reason = self.detector.is_valid_plate_region(plate_img)
        self.assertTrue(valid, f"Genuine plate should be accepted, but rejected with: {reason}")

if __name__ == "__main__":
    unittest.main()
