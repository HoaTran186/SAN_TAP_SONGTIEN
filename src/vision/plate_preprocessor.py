import cv2
import numpy as np
from typing import Tuple, Optional

class PlatePreprocessor:
    """
    Stage 2: OpenCV Plate Deskew, Crop & Contrast Enhancement
    1. Crops plate with padding.
    2. Corrects tilt / rotation (deskew) via minAreaRect.
    3. Enhances contrast via CLAHE (handles rain, shade, glare).
    4. Provides optimized color and grayscale views for OCR.
    """
    def __init__(self, padding_ratio: float = 0.08, target_height: int = 140):
        self.padding_ratio = padding_ratio
        self.target_height = target_height
        self.clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))

    def crop_with_padding(self, frame: np.ndarray, bbox: Tuple[int, int, int, int]) -> np.ndarray:
        x, y, w, h = bbox
        frame_h, frame_w = frame.shape[:2]

        pad_x = int(w * self.padding_ratio)
        pad_y = int(h * self.padding_ratio)

        x1 = max(0, x - pad_x)
        y1 = max(0, y - pad_y)
        x2 = min(frame_w, x + w + pad_x)
        y2 = min(frame_h, y + h + pad_y)

        crop = frame[y1:y2, x1:x2]
        return crop.copy() if crop.size > 0 else np.zeros((10, 10, 3), dtype=np.uint8)

    def deskew_plate(self, crop: np.ndarray) -> np.ndarray:
        """Estimates tilt angle using minAreaRect and rotates crop to be horizontal."""
        if crop is None or crop.size == 0:
            return crop

        h, w = crop.shape[:2]
        if h < 15 or w < 30:
            return crop

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edged = cv2.Canny(blurred, 50, 150)

        contours, _ = cv2.findContours(edged, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return crop

        # Find largest rectangular-like contour
        best_rect = None
        max_area = 0
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area > max_area and area > 0.15 * (w * h):
                max_area = area
                best_rect = cv2.minAreaRect(cnt)

        if best_rect is None:
            return crop

        (cx, cy), (rw, rh), angle = best_rect
        if rw < rh:
            angle = angle - 90.0

        # Only deskew if tilt is between -35 and +35 degrees
        if -35.0 <= angle <= 35.0 and abs(angle) > 1.5:
            m = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
            rotated = cv2.warpAffine(crop, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            return rotated

        return crop

    def enhance_contrast(self, crop: np.ndarray) -> np.ndarray:
        """Enhances contrast using CLAHE on the L channel of LAB color space."""
        if crop is None or crop.size == 0:
            return crop

        lab = cv2.cvtColor(crop, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l_enhanced = self.clahe.apply(l)
        enhanced_lab = cv2.merge((l_enhanced, a, b))
        enhanced_bgr = cv2.cvtColor(enhanced_lab, cv2.COLOR_LAB2BGR)
        return enhanced_bgr

    def preprocess(self, frame: np.ndarray, bbox: Tuple[int, int, int, int]) -> Tuple[np.ndarray, np.ndarray]:
        """
        Executes full preprocessing pipeline:
        Returns: (color_enhanced_crop, deskewed_grayscale_crop)
        """
        raw_crop = self.crop_with_padding(frame, bbox)
        deskewed = self.deskew_plate(raw_crop)
        enhanced = self.enhance_contrast(deskewed)

        # Normalize height for OCR consistency based on aspect ratio
        eh, ew = enhanced.shape[:2]
        if eh > 0 and ew > 0:
            aspect = ew / float(eh)
            des_h = 200 if aspect < 2.2 else self.target_height
            if eh != des_h:
                scale = des_h / float(eh)
                enhanced = cv2.resize(enhanced, (int(ew * scale), des_h), interpolation=cv2.INTER_CUBIC)

        gray = cv2.cvtColor(enhanced, cv2.COLOR_BGR2GRAY)
        return enhanced, gray
