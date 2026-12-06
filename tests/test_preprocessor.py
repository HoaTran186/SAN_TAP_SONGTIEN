import unittest
import numpy as np
import cv2
from src.vision.plate_preprocessor import PlatePreprocessor

class TestPlatePreprocessor(unittest.TestCase):
    def setUp(self):
        self.prep = PlatePreprocessor(padding_ratio=0.1, target_height=140)

    def test_crop_with_padding(self):
        frame = np.zeros((500, 500, 3), dtype=np.uint8)
        bbox = (100, 100, 50, 30)
        crop = self.prep.crop_with_padding(frame, bbox)
        # Bounding box 50x30 with 10% padding -> w=60, h=36
        self.assertGreaterEqual(crop.shape[1], 50)
        self.assertGreaterEqual(crop.shape[0], 30)

    def test_deskew_and_enhance(self):
        # Create a tilted plate rectangle image
        crop = np.zeros((100, 200, 3), dtype=np.uint8)
        cv2.rectangle(crop, (20, 20), (180, 80), (200, 200, 200), -1)
        
        deskewed = self.prep.deskew_plate(crop)
        self.assertEqual(deskewed.shape, crop.shape)

        enhanced = self.prep.enhance_contrast(crop)
        self.assertEqual(enhanced.shape, crop.shape)

    def test_preprocess_pipeline(self):
        frame = np.ones((400, 400, 3), dtype=np.uint8) * 128
        bbox = (50, 50, 100, 40)
        color_crop, gray_crop = self.prep.preprocess(frame, bbox)

        self.assertEqual(color_crop.shape[0], 140)  # Target height
        self.assertEqual(len(gray_crop.shape), 2)   # Grayscale
        self.assertEqual(gray_crop.shape[0], 140)

if __name__ == "__main__":
    unittest.main()
