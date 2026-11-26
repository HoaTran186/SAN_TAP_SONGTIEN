import cv2
import numpy as np
from typing import List, Tuple, Optional, Dict, Any

class PlateDetectionResult:
    def __init__(self, bbox: Tuple[int, int, int, int], cropped_plate: np.ndarray, confidence: float, is_valid: bool = True):
        self.bbox = bbox  # (x, y, w, h)
        self.cropped_plate = cropped_plate
        self.confidence = confidence
        self.is_valid = is_valid

class PlateDetector:
    """
    Locates license plates on vehicle images and filters out false positives
    such as window decals, stickers, phone numbers, and roadside text.
    """
    def __init__(
        self,
        min_aspect_ratio: float = 1.1,
        max_aspect_ratio: float = 5.2,
        min_area: int = 1500,
        max_area: int = 150000,
        min_white_ratio: float = 0.35
    ):
        self.min_aspect_ratio = min_aspect_ratio
        self.max_aspect_ratio = max_aspect_ratio
        self.min_area = min_area
        self.max_area = max_area
        self.min_white_ratio = min_white_ratio

    def is_valid_plate_region(self, crop: np.ndarray) -> Tuple[bool, str]:
        """
        Validates whether a cropped candidate image is a genuine vehicle license plate:
        1. Aspect ratio: Standard Vietnamese plates are either ~1.4 (square) or ~4.2 (long).
        2. Color & Brightness: Plates have a dominant reflective white background with dark black characters.
           Decals on tinted glass have dark background with gold/white text (inverted polarity).
        """
        if crop is None or crop.size == 0:
            return False, "Empty crop"

        h, w = crop.shape[:2]
        if h == 0 or w == 0:
            return False, "Zero dimension"

        aspect_ratio = w / float(h)
        if not (self.min_aspect_ratio <= aspect_ratio <= self.max_aspect_ratio):
            return False, f"Invalid aspect ratio: {aspect_ratio:.2f}"

        area = w * h
        if area < self.min_area or area > self.max_area:
            return False, f"Invalid area: {area}"

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if len(crop.shape) == 3 else crop

        # Calculate brightness distribution
        mean_brightness = float(np.mean(gray))
        
        # Calculate percentage of bright pixels (white plate background)
        # In typical outdoor lighting, plate background pixels are > 120
        white_pixels = np.sum(gray > 115)
        white_ratio = white_pixels / float(gray.size)

        # Decal rejection: If the background is mostly dark (tinted car window),
        # mean_brightness is low (< 80) and white_ratio is low (< 0.25).
        if mean_brightness < 75.0 or white_ratio < 0.25:
            return False, f"Rejected as decal/dark background (mean={mean_brightness:.1f}, white_ratio={white_ratio:.2f})"

        # Check border contrast / edge density
        edges = cv2.Canny(gray, 50, 150)
        edge_density = np.sum(edges > 0) / float(gray.size)
        if edge_density < 0.03 or edge_density > 0.45:
            return False, f"Invalid edge density: {edge_density:.2f}"

        return True, "Valid plate"

    def detect_plates_from_car(self, car_img: np.ndarray) -> List[PlateDetectionResult]:
        """
        Extract plate candidates from a vehicle image using contour and color filtering.
        Restricts search to the lower portion of the vehicle (bumper zone) to avoid windshield decals.
        """
        if car_img is None or car_img.size == 0:
            return []

        h, w = car_img.shape[:2]
        # Restrict ROI: Plates are on the bumper / lower half of the vehicle.
        # Windshield decals are in the upper 45%, so ignore y < 0.40 * h.
        roi_y_start = int(h * 0.35)
        roi = car_img[roi_y_start:, :]

        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        
        # Morphological gradient to highlight plate borders
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (17, 3))
        tophat = cv2.morphologyEx(gray_roi, cv2.MORPH_TOPHAT, kernel)
        
        # Threshold
        _, thresh = cv2.threshold(tophat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        
        # Close gaps
        close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (21, 5))
        closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, close_kernel)
        
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        candidates = []
        for cnt in contours:
            x, y, cw, ch = cv2.boundingRect(cnt)
            # Map back to full car coordinates
            actual_y = y + roi_y_start
            
            crop = car_img[actual_y:actual_y+ch, x:x+cw]
            valid, reason = self.is_valid_plate_region(crop)
            if valid:
                candidates.append(PlateDetectionResult(
                    bbox=(x, actual_y, cw, ch),
                    cropped_plate=crop,
                    confidence=0.90,
                    is_valid=True
                ))

        return candidates
