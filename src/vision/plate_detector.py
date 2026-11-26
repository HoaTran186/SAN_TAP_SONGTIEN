import os
import cv2
import numpy as np
from typing import List, Tuple, Optional
from src.config import settings

os.environ["YOLO_CONFIG_DIR"] = str(settings.MODELS_DIR)

class PlateDetectionResult:
    def __init__(self, bbox: Tuple[int, int, int, int], cropped_plate: np.ndarray, confidence: float = 0.90):
        self.bbox = bbox  # (x, y, w, h)
        self.cropped_plate = cropped_plate
        self.confidence = confidence

class PlateDetector:
    """
    Vehicle-First License Plate Detector:
    1. Uses YOLOv8 to locate vehicle (car, truck, bus).
    2. Strictly ignores camera OSD watermark zones ('IPC' at bottom-left, timestamp at top-right).
    3. Yields the vehicle's bumper ROI directly and high-contrast plate candidates.
    """
    def __init__(
        self,
        min_aspect_ratio: float = 1.0,
        max_aspect_ratio: float = 5.5,
        min_area: int = 400,
        max_area: int = 300000,
        yolo_path: str = settings.YOLO_MODEL_PATH
    ):
        self.min_aspect_ratio = min_aspect_ratio
        self.max_aspect_ratio = max_aspect_ratio
        self.min_area = min_area
        self.max_area = max_area
        self.yolo = None
        self._init_yolo(yolo_path)

    def _init_yolo(self, yolo_path: str):
        try:
            if os.path.exists(yolo_path):
                from ultralytics import YOLO
                self.yolo = YOLO(yolo_path)
        except Exception:
            pass

    def is_in_camera_watermark_zone(self, x: int, y: int, w: int, h: int, frame_w: int, frame_h: int) -> bool:
        # Bottom-left IPC watermark zone
        if (x + w) < (0.25 * frame_w) and (y + h) > (0.75 * frame_h):
            return True
        # Top-right timestamp zone
        if x > (0.65 * frame_w) and y < (0.20 * frame_h):
            return True
        return False

    def is_valid_plate_region(self, crop: np.ndarray) -> Tuple[bool, str]:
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
        mean_brightness = float(np.mean(gray))
        white_pixels = np.sum(gray > 100)
        white_ratio = white_pixels / float(gray.size)

        # Reject pure black or dark pavement
        if mean_brightness < 40.0 or white_ratio < 0.12:
            return False, "Dark background / Not a plate"

        edges = cv2.Canny(gray, 40, 150)
        edge_density = np.sum(edges > 0) / float(gray.size)
        if edge_density < 0.01 or edge_density > 0.60:
            return False, "Invalid edge density"

        return True, "Valid"

    def detect_plates_from_frame(self, frame: np.ndarray) -> List[PlateDetectionResult]:
        if frame is None or frame.size == 0:
            return []

        frame_h, frame_w = frame.shape[:2]
        vehicle_boxes = []

        # 1. Vehicle-First Detection with YOLO
        if self.yolo is not None:
            try:
                results = self.yolo(frame, imgsz=640, verbose=False, conf=0.20)
                for r in results:
                    for box in r.boxes:
                        cls_id = int(box.cls[0])
                        # Classes: 2: car, 3: motorcycle, 5: bus, 7: truck
                        if cls_id in [2, 3, 5, 7]:
                            bx1, by1, bx2, by2 = map(int, box.xyxy[0])
                            vw = bx2 - bx1
                            vh = by2 - by1
                            # Filter tiny noise boxes (< 4% of frame)
                            if vw > 0.04 * frame_w and vh > 0.04 * frame_h:
                                vehicle_boxes.append((bx1, by1, vw, vh))
            except Exception:
                pass

            # IF YOLO is running and NO vehicle is present: stop to avoid empty pavement false scans
            if not vehicle_boxes:
                return []

        # Fallback if YOLO not loaded: search lower central zone
        if not vehicle_boxes:
            vehicle_boxes = [(int(frame_w * 0.15), int(frame_h * 0.35), int(frame_w * 0.70), int(frame_h * 0.60))]

        candidates = []
        for (vx, vy, vw, vh) in vehicle_boxes:
            # Lower 60% of the vehicle (bumper / plate region)
            roi_y1 = vy + int(vh * 0.40)
            roi_y2 = min(frame_h, vy + vh)
            roi_x1 = max(0, vx + int(vw * 0.05))
            roi_x2 = min(frame_w, vx + int(vw * 0.95))

            bumper_crop = frame[roi_y1:roi_y2, roi_x1:roi_x2]
            if bumper_crop.size == 0:
                continue

            # Candidate 1: Direct bumper crop for CRAFT neural text detection
            if not self.is_in_camera_watermark_zone(roi_x1, roi_y1, roi_x2 - roi_x1, roi_y2 - roi_y1, frame_w, frame_h):
                candidates.append(PlateDetectionResult(
                    bbox=(roi_x1, roi_y1, roi_x2 - roi_x1, roi_y2 - roi_y1),
                    cropped_plate=bumper_crop,
                    confidence=0.85
                ))

            # Candidate 2: High-contrast rectangular contours
            try:
                gray_roi = cv2.cvtColor(bumper_crop, cv2.COLOR_BGR2GRAY)
                kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (17, 3))
                tophat = cv2.morphologyEx(gray_roi, cv2.MORPH_TOPHAT, kernel)
                _, thresh = cv2.threshold(tophat, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (21, 5))
                closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, close_kernel)
                contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

                for cnt in contours:
                    cx, cy, cw, ch = cv2.boundingRect(cnt)
                    abs_x = roi_x1 + cx
                    abs_y = roi_y1 + cy

                    if self.is_in_camera_watermark_zone(abs_x, abs_y, cw, ch, frame_w, frame_h):
                        continue

                    plate_crop = frame[abs_y:abs_y+ch, abs_x:abs_x+cw]
                    valid, _ = self.is_valid_plate_region(plate_crop)
                    if valid:
                        candidates.append(PlateDetectionResult(
                            bbox=(abs_x, abs_y, cw, ch),
                            cropped_plate=plate_crop,
                            confidence=0.92
                        ))
            except Exception:
                pass

        return candidates
