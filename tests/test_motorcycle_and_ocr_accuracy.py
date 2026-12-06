import os
import sys
sys.path.insert(0, ".")
os.environ["YOLO_CONFIG_DIR"] = "D:\\SAN_TAP_SONGTIEN\\models"
import unittest
import cv2
from src.vision.plate_detector import YOLOPlateDetector
from src.vision.ocr_engine import PaddleOCREngine
from src.vision.vn_plate_rules import vn_plate_rules

class TestMotorcycleAndOCRAccuracy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detector = YOLOPlateDetector()
        cls.ocr = PaddleOCREngine()

    def test_motorcycle_capture_completely_rejected(self):
        moto_img_path = "data/recordings/car_IN_63D_139_50_20261129_141025.jpg"
        if not os.path.exists(moto_img_path):
            self.skipTest("Sample image not found")
        img = cv2.imread(moto_img_path)
        dets = self.detector.detect(img)
        self.assertEqual(len(dets), 0, "Motorcycle plate must be completely rejected by YOLO detector")

    def test_truck_rear_square_plate_accuracy(self):
        plate_path = "data/recordings/plate_IN_63C_215_42_20261129_140840.jpg"
        if not os.path.exists(plate_path):
            self.skipTest("Sample image not found")
        img = cv2.imread(plate_path)
        ocr_results = self.ocr.read_text(img)
        tokens = [r.text for r in ocr_results]
        parsed = vn_plate_rules.process(tokens)
        self.assertEqual(parsed, "63C-215.17", "Square truck plate must resolve accurately to 63C-215.17")

    def test_truck_front_long_plate_accuracy(self):
        plate_path = "data/recordings/plate_OUT_63D_215_17_20261129_140827.jpg"
        if not os.path.exists(plate_path):
            self.skipTest("Sample image not found")
        img = cv2.imread(plate_path)
        ocr_results = self.ocr.read_text(img)
        tokens = [r.text for r in ocr_results]
        parsed = vn_plate_rules.process(tokens)
        self.assertEqual(parsed, "63C-215.17", "Front long plate must resolve accurately to 63C-215.17 (not 63D)")

    def test_car_long_plate_accuracy(self):
        plate_path = "data/recordings/plate_IN_62A_525_34_20261129_140911.jpg"
        if not os.path.exists(plate_path):
            self.skipTest("Sample image not found")
        img = cv2.imread(plate_path)
        ocr_results = self.ocr.read_text(img)
        tokens = [r.text for r in ocr_results]
        parsed = vn_plate_rules.process(tokens)
        self.assertEqual(parsed, "62A-525.34", "Car plate must resolve accurately to 62A-525.34")

if __name__ == "__main__":
    unittest.main()
