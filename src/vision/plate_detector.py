import os
import cv2
import numpy as np
from typing import List, Tuple, Optional, Dict, Any
from src.config import settings

os.environ["YOLO_CONFIG_DIR"] = str(settings.MODELS_DIR)

class PlateDetectionResult:
    def __init__(self, bbox: Tuple[int, int, int, int], cropped_plate: np.ndarray, confidence: float, is_valid: bool = True):
        self.bbox = bbox  # (x, y, w, h)
        self.cropped_plate = cropped_plate
        self.confidence = confidence
        self.is_valid = is_valid

class PlateDetector:
    """
    Locates license plates on vehicle images and filters out false positives
    such as window decals, stickers, phone numbers, road speed bumps, and camera OSD watermarks ('IPC').
    """
    def __init__(
        self,
        min_aspect_ratio: float = 1.1,
        max_aspect_ratio: float = 5.2,
        min_area: int = 1500,
        max_area: int = 150000,
        min_white_ratio: float = 0.35,
        yolo_path: str = settings.YOLO_MODEL_PATH
    ):
        self.min_aspect_ratio = min_aspect_ratio
        self.max_aspect_ratio = max_aspect_ratio
        self.min_area = min_area
        self.max_area = max_area
        self.min_white_ratio = min_white_ratio
        
        self.yolo = None
        self._init_yolo(yolo_path)

    def _init_yolo(self, yolo_path: str):
        try:
            if os.path.exists(yolo_path):
                from ultralytics import YOLO
                self.yolo = YOLO(yolo_path)
        except Exception as e:
            print(f"[PlateDetector] YOLO init note: {e}")

    def is_in_camera_watermark_zone(self, x: int, y: int, w: int, h: int, frame_w: int, frame_h: int) -> bool:
        """
        Rejects any detection located in camera OSD overlay zones:
        1. Bottom-Left corner: 'IPC' camera firmware watermark (x < 22%, y > 78%).
        2. Top-Right corner: Camera timestamp (x > 70%, y < 18%).
        """
        # Bottom-left IPC watermark zone
        if (x + w) < (0.25 * frame_w) and (y + h) > (0.75 * frame_h):
            return True

        # Top-right timestamp zone
        if x > (0.65 * frame_w) and y < (0.20 * frame_h):
            return True

        return False

    def is_valid_plate_region(self, crop: np.ndarray) -> Tuple[bool, str]:
        """
        Validates whether a cropped candidate image is a genuine vehicle license plate:
        1. Aspect ratio: Standard Vietnamese plates are either ~1.4 (square) or ~4.2 (long).
        2. Color & Brightness: Plates have a dominant reflective white background with dark black characters.
           Decals and road asphalt have dark/colored backgrounds.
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
        white_pixels = np.sum(gray > 115)
        white_ratio = white_pixels / float(gray.size)

        # Decal / speed bump / dark road rejection
        if mean_brightness < 75.0 or white_ratio < 0.25:
            return False, f"Rejected as decal/dark background (mean={mean_brightness:.1f}, white_ratio={white_ratio:.2f})"

        # Check edge density
        edges = cv2.Canny(gray, 50, 150)
        edge_density = np.sum(edges > 0) / float(gray.size)
        if edge_density < 0.03 or edge_density > 0.45:
            return False, f"Invalid edge density: {edge_density:.2f}"

        return True, "Valid plate"

    def detect_plates_from_car(self, frame: np.ndarray) -> List[PlateDetectionResult]:
        """
        Vehicle-First Plate Detection:
        1. First locates vehicle (car, truck, bus) using YOLOv8.
           If NO vehicle is present, returns empty list immediately!
        2. Searches for license plates strictly inside the vehicle's bumper region.
        3. Strictly rejects camera OSD overlay zones ('IPC', timestamps).
        """
        if frame is None or frame.size == 0:
            return []

        frame_h, frame_w = frame.shape[:2]
        vehicle_boxes = []

        # 1. Run YOLOv8 vehicle detection if available
        if self.yolo is not None:
            try:
                # Fast inference on 640 downscaled image
                results = self.yolo(frame, imgsz=640, verbose=False, conf=0.35)
                for r in results:
                    for box in r.boxes:
                        cls_id = int(box.cls[0])
                        # Classes: 2: car, 3: motorcycle, 5: bus, 7: truck
                        if cls_id in [2, 3, 5, 7]:
                            bx1, by1, bx2, by2 = map(int, box.xyxy[0])
                            # Only accept realistic vehicle sizes (not tiny distant specs)
                            vw = bx2 - bx1
                            vh = by2 - by1
                            if vw > 0.12 * frame_w and vh > 0.12 * frame_h:
                                vehicle_boxes.append((bx1, by1, vw, vh))
            except Exception:
                pass

            # IF YOLO is active and NO vehicle is in frame, STOP!
            # Do NOT search on empty road/speed bump!
            if not vehicle_boxes:
                return []

        # If no YOLO vehicle detected and YOLO wasn't loaded, fallback to vehicle area
        if not vehicle_boxes:
            # Fallback: only lower half of screen, avoiding OSD corners
            vehicle_boxes = [(int(frame_w * 0.15), int(frame_h * 0.35), int(frame_w * 0.70), int(frame_h * 0.60))]

        candidates = []
        for (vx, vy, vw, vh) in vehicle_boxes:
            # Restrict plate search to the lower 50% of the vehicle (bumper / trunk area)
            roi_y1 = vy + int(vh * 0.45)
            roi_y2 = min(frame_h, vy + vh)
            roi_x1 = max(0, vx)
            roi_x2 = min(frame_w, vx + vw)

            car_crop = frame[roi_y1:roi_y2, roi_x1:roi_x2]
            if car_crop.size == 0:
                continue

            gray_roi = cv2.cvtColor(car_crop, cv2.COLOR_BGR2GRAY)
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

                # Check if it hits camera watermark zones ('IPC')
                if self.is_in_camera_watermark_zone(abs_x, abs_y, cw, ch, frame_w, frame_h):
                    continue

                plate_candidate_crop = frame[abs_y:abs_y+ch, abs_x:abs_x+cw]
                valid, reason = self.is_valid_plate_region(plate_candidate_crop)
                if valid:
                    candidates.append(PlateDetectionResult(
                        bbox=(abs_x, abs_y, cw, ch),
                        cropped_plate=plate_candidate_crop,
                        confidence=0.92,
                        is_valid=True
                    ))

        return candidates
