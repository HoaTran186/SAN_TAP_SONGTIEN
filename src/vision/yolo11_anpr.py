import os
import re
import cv2
import numpy as np
from typing import List, Tuple, Optional, Dict, Any
from src.config import settings
from src.database.db_service import db_service

os.environ["YOLO_CONFIG_DIR"] = str(settings.MODELS_DIR)

class PlateCandidate:
    def __init__(self, bbox: Tuple[int, int, int, int], cropped_plate: np.ndarray, confidence: float):
        self.bbox = bbox  # (x, y, w, h)
        self.cropped_plate = cropped_plate
        self.confidence = confidence

class YOLO11ANPR:
    """
    2-Stage YOLOv11 License Plate Recognition Pipeline:
    Stage 1: YOLOv11 Plate Detector -> Detects and crops license plates (1-line and 2-line).
    Stage 2: YOLOv11 Character Recognizer -> Detects characters (0-9, A-Z), sorts spatially,
             and reconstructs the full Vietnamese license plate string (e.g. 63A-315.37).
    """
    def __init__(
        self,
        plate_model_path: str = settings.YOLO_PLATE_MODEL_PATH,
        char_model_path: str = settings.YOLO_CHAR_MODEL_PATH,
        plate_conf: float = 0.25,
        char_conf: float = 0.25
    ):
        self.plate_model_path = plate_model_path
        self.char_model_path = char_model_path
        self.plate_conf = plate_conf
        self.char_conf = char_conf

        self.plate_model = None
        self.char_model = None
        self._load_models()

    def _load_models(self):
        try:
            from ultralytics import YOLO
            if os.path.exists(self.plate_model_path):
                self.plate_model = YOLO(self.plate_model_path)
                print(f"[YOLO11 ANPR] ✅ Đã tải mô hình Bắt Biển Số: {self.plate_model_path}")
            else:
                print(f"[YOLO11 ANPR] ⚠️ Chưa tìm thấy file mô hình biển số tại: {self.plate_model_path}")

            if os.path.exists(self.char_model_path):
                self.char_model = YOLO(self.char_model_path)
                print(f"[YOLO11 ANPR] ✅ Đã tải mô hình Bắt Ký Tự (Char): {self.char_model_path}")
            else:
                print(f"[YOLO11 ANPR] ⚠️ Chưa tìm thấy file mô hình ký tự tại: {self.char_model_path}")
        except Exception as e:
            print(f"[YOLO11 ANPR] Lỗi khi nạp mô hình: {e}")

    def is_in_watermark_zone(self, x: int, y: int, w: int, h: int, frame_w: int, frame_h: int) -> bool:
        # Ignore bottom-left IPC watermark zone
        if (x + w) < (0.25 * frame_w) and (y + h) > (0.75 * frame_h):
            return True
        # Ignore top-right timestamp zone
        if x > (0.65 * frame_w) and y < (0.20 * frame_h):
            return True
        return False

    def detect_plates(self, frame: np.ndarray) -> List[PlateCandidate]:
        """Stage 1: Detects license plate bounding boxes in the frame."""
        if frame is None or frame.size == 0 or self.plate_model is None:
            return []

        frame_h, frame_w = frame.shape[:2]
        candidates = []

        try:
            results = self.plate_model(frame, imgsz=640, verbose=False, conf=self.plate_conf)
            for r in results:
                for box in r.boxes:
                    bx1, by1, bx2, by2 = map(int, box.xyxy[0])
                    conf = float(box.conf[0])
                    bw = bx2 - bx1
                    bh = by2 - by1

                    if bw < 20 or bh < 10:
                        continue

                    if self.is_in_watermark_zone(bx1, by1, bw, bh, frame_w, frame_h):
                        continue

                    # Pad slightly (5%) to avoid cutting off edge characters
                    pad_x = int(bw * 0.05)
                    pad_y = int(bh * 0.05)
                    cx1 = max(0, bx1 - pad_x)
                    cy1 = max(0, by1 - pad_y)
                    cx2 = min(frame_w, bx2 + pad_x)
                    cy2 = min(frame_h, by2 + pad_y)

                    crop = frame[cy1:cy2, cx1:cx2]
                    if crop.size > 0:
                        candidates.append(PlateCandidate(
                            bbox=(bx1, by1, bw, bh),
                            cropped_plate=crop,
                            confidence=conf
                        ))
        except Exception as e:
            print(f"[YOLO11 ANPR] Lỗi phát hiện biển số: {e}")

        return candidates

    def recognize_characters(self, plate_crop: np.ndarray) -> Optional[str]:
        """
        Stage 2: Runs YOLOv11 Char model to detect characters,
        clusters them into rows (for 2-line vs 1-line plates),
        sorts horizontally, and formats into Vietnamese license plate notation.
        """
        if plate_crop is None or plate_crop.size == 0 or self.char_model is None:
            return None

        h, w = plate_crop.shape[:2]
        detected_chars = []

        try:
            # Resize crop to standard character inference size (e.g. 320x320)
            res = self.char_model(plate_crop, imgsz=320, verbose=False, conf=self.char_conf)
            names = self.char_model.names

            for r in res:
                for box in r.boxes:
                    cls_id = int(box.cls[0])
                    char_label = str(names.get(cls_id, cls_id)).upper()
                    bx1, by1, bx2, by2 = map(int, box.xyxy[0])
                    center_x = (bx1 + bx2) / 2.0
                    center_y = (by1 + by2) / 2.0
                    detected_chars.append({
                        "label": char_label,
                        "x": center_x,
                        "y": center_y,
                        "w": bx2 - bx1,
                        "h": by2 - by1
                    })
        except Exception as e:
            print(f"[YOLO11 ANPR] Lỗi nhận diện ký tự: {e}")
            return None

        if not detected_chars:
            return None

        # Filter noise labels if any
        NOISE = {"TAPLAI", "XE", "TRUONG", "SONGTIEN", "IPC", "TIEN"}
        detected_chars = [c for c in detected_chars if c["label"] not in NOISE]
        if not detected_chars:
            return None

        # Determine if plate is 2-line or 1-line
        # For 2-line plates: characters have distinct y coordinates (top row vs bottom row)
        aspect_ratio = float(w) / float(h)
        is_square = aspect_ratio < 2.0

        if is_square:
            # 2-line plate clustering based on y midpoint
            mid_y = h / 2.0
            row1 = [c for c in detected_chars if c["y"] <= mid_y]
            row2 = [c for c in detected_chars if c["y"] > mid_y]

            row1.sort(key=lambda c: c["x"])
            row2.sort(key=lambda c: c["x"])

            p1_str = "".join([c["label"] for c in row1])
            p2_str = "".join([c["label"] for c in row2])

            raw_plate = f"{p1_str}-{p2_str}" if p2_str else p1_str
        else:
            # 1-line plate: sort all characters horizontally
            detected_chars.sort(key=lambda c: c["x"])
            raw_plate = "".join([c["label"] for c in detected_chars])

        return self.format_and_match(raw_plate)

    def format_and_match(self, raw_plate: str) -> Optional[str]:
        """Formats into standard Vietnamese plate (63A-xxx.xx) and snaps to whitelist if registered."""
        clean = re.sub(r"[^A-Za-z0-9]", "", raw_plate).upper()

        # Check whitelist match first
        registered = db_service.get_registered_plates()
        for reg in registered:
            clean_reg = re.sub(r"[^A-Za-z0-9]", "", reg).upper()
            if clean == clean_reg:
                return reg

        # 8-char: 63A44773 -> 63A-447.73
        m8 = re.match(r"^(\d{2})([A-Z])(\d{3})(\d{2})$", clean)
        if m8:
            return f"{m8.group(1)}{m8.group(2)}-{m8.group(3)}.{m8.group(4)}"

        # 7-char: 63A2543 -> 63A-254.37
        m7 = re.match(r"^(\d{2})([A-Z])(\d{4})$", clean)
        if m7:
            return f"{m7.group(1)}{m7.group(2)}-{m7.group(3)}"

        # 9-char: 63LD00123 -> 63LD-001.23
        m9 = re.match(r"^(\d{2})([A-Z]{1,2}\d?)(\d{3})(\d{2})$", clean)
        if m9:
            return f"{m9.group(1)}{m9.group(2)}-{m9.group(3)}.{m9.group(4)}"

        return raw_plate if len(clean) >= 6 else None
