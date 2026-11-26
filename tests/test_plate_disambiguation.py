import unittest
import cv2
from src.vision.plate_ocr import PlateOCR

class TestPlateDisambiguation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ocr = PlateOCR()

    def test_disambiguate_44773_not_44173(self):
        """
        Verify that plate 63A 447.73 is correctly recognized as '63A-447.73',
        resolving the 1 vs 7 confusion bug!
        """
        img = cv2.imread("tests/data/44773_plate.jpg")
        self.assertIsNotNone(img)

        result = self.ocr.read_plate(img)
        self.assertEqual(result, "63A-447.73", f"Expected '63A-447.73' but got '{result}'")

    def test_disambiguate_25437_not_25737(self):
        """
        Verify that plate 63A 254.37 is correctly recognized as '63A-254.37',
        resolving the 4 vs 7 confusion bug!
        """
        img = cv2.imread("tests/data/25437_plate.jpg")
        self.assertIsNotNone(img)

        result = self.ocr.read_plate(img)
        self.assertEqual(result, "63A-254.37", f"Expected '63A-254.37' but got '{result}'")

    def test_reject_ipc_watermark_and_non_plate_strings(self):
        """
        Verify that camera watermark text 'IPC' or non-plate words
        are strictly rejected and return None!
        """
        self.assertIsNone(self.ocr.format_plate("IPC"))
        self.assertIsNone(self.ocr.format_plate("ZALO0853783912"))
        self.assertIsNone(self.ocr.format_plate("XE"))
        self.assertIsNone(self.ocr.format_plate("CACHANG"))

if __name__ == "__main__":
    unittest.main()
