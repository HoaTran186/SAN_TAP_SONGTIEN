import os
import cv2
import torch
import threading
import numpy as np
from typing import List, Tuple, Optional
from src.config import settings

os.environ["YOLO_CONFIG_DIR"] = str(settings.MODELS_DIR)

class PlateDetectionBox:
    def __init__(self, bbox: Tuple[int, int, int, int], confidence: float, class_id: int = 0):
        self.bbox = bbox  # (x, y, w, h)
        self.confidence = confidence
        self.class_id = class_id

class YOLOPlateDetector:
    """
    Stage 1: YOLO Plate Detector + Vehicle Classifier
    1. Detects license plate bounding boxes directly using YOLO plate model.
    2. Runs YOLO vehicle model (classes 2: car, 3: motorcycle, 5: bus, 7: truck).
    3. Strictly filters out plates that belong to motorcycles (class 3) or two-wheelers.
    Auto-detects GPU (cuda:0) if available.
    """
    def __init__(
        self,
        model_path: str = settings.YOLO_PLATE_MODEL_PATH,
        fallback_model_path: str = settings.YOLO_VEHICLE_MODEL_PATH,
        conf_thresh: float = 0.16,
        device: Optional[str] = None
    ):
        self.model_path = model_path
        self.fallback_model_path = fallback_model_path
        self.conf_thresh = conf_thresh
        self.device = device or ("cuda:0" if torch.cuda.is_available() else "cpu")
        # Tắt FP16 (half=False) vì dòng card GTX 1650 / 1650 Ti / 1660 hay bị lỗi NaN (0 kết quả) với YOLO FP16
        self.use_half = False
        self._infer_lock = threading.Lock()
        self.model = None
        self.vehicle_model = None
        self.is_custom_plate_model = False
        self._init_models()

    def _init_models(self):
        try:
            from ultralytics import YOLO
            dev_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() and self.device.startswith("cuda") else "CPU"
            print(f"[YOLOPlateDetector] 🚀 Thiết bị suy luận: {self.device} ({dev_name})")

            # 1. License Plate Model
            if os.path.exists(self.model_path):
                self.model = YOLO(self.model_path)
                try:
                    self.model.to(self.device)
                except Exception:
                    pass
                self.is_custom_plate_model = True
                print(f"[YOLOPlateDetector] ✅ Đã nạp mô hình phát hiện biển số [{dev_name}]: {self.model_path}")
            elif os.path.exists(self.fallback_model_path):
                self.model = YOLO(self.fallback_model_path)
                try:
                    self.model.to(self.device)
                except Exception:
                    pass
                self.is_custom_plate_model = False
                print(f"[YOLOPlateDetector] ℹ️ Đang dùng mô hình phương tiện (fallback) [{dev_name}]: {self.fallback_model_path}")

            # 2. Vehicle Classifier Model (COCO classes for motorcycle rejection)
            if os.path.exists(self.fallback_model_path):
                self.vehicle_model = YOLO(self.fallback_model_path)
                try:
                    self.vehicle_model.to(self.device)
                except Exception:
                    pass
                print(f"[YOLOPlateDetector] ✅ Đã nạp mô hình lọc phương tiện [{dev_name}]: {self.fallback_model_path}")
        except Exception as e:
            print(f"[YOLOPlateDetector] Lỗi nạp mô hình: {e}")

    def is_in_watermark_zone(self, x: int, y: int, w: int, h: int, frame_w: int, frame_h: int) -> bool:
        # Ignore bottom-left IPC watermark zone
        if (x + w) < (0.25 * frame_w) and (y + h) > (0.75 * frame_h):
            return True
        # Ignore top-right timestamp zone
        if x > (0.65 * frame_w) and y < (0.20 * frame_h):
            return True
        return False

    @staticmethod
    def is_point_in_box(px: float, py: float, box: Tuple[int, int, int, int], margin: float = 0.10) -> bool:
        bx1, by1, bx2, by2 = box
        bw = bx2 - bx1
        bh = by2 - by1
        return (bx1 - bw * margin) <= px <= (bx2 + bw * margin) and (by1 - bh * margin) <= py <= (by2 + bh * margin)

    def detect(self, frame: np.ndarray) -> List[PlateDetectionBox]:
        if frame is None or frame.size == 0 or self.model is None:
            return []

        frame_h, frame_w = frame.shape[:2]
        detections: List[PlateDetectionBox] = []

        # Thu nhỏ khung hình 2K xuống 960px trước khi đưa vào YOLO (YOLO cũng tự resize về 640px)
        # Giảm 7 lần tải CPU/RAM mà vẫn giữ 100% độ nhạy & cắt biển số trên ảnh 2K gốc!
        if frame_w > 960:
            scale_x = frame_w / 960.0
            det_h = int(frame_h / scale_x)
            scale_y = frame_h / float(det_h)
            infer_frame = cv2.resize(frame, (960, det_h), interpolation=cv2.INTER_LINEAR)
        else:
            scale_x = 1.0
            scale_y = 1.0
            infer_frame = frame

        try:
            # 1. Chạy phát hiện biển số trước trên ảnh 960px (siêu nhẹ CPU, giữ mượt camera)
            candidate_boxes = []
            with self._infer_lock:
                results = self.model(
                    infer_frame, imgsz=640, verbose=False, conf=self.conf_thresh,
                    device=self.device, half=self.use_half
                )
            for r in results:
                for box in r.boxes:
                    cls_id = int(box.cls[0])
                    conf = float(box.conf[0])
                    rx1, ry1, rx2, ry2 = map(float, box.xyxy[0])
                    bx1 = int(rx1 * scale_x)
                    by1 = int(ry1 * scale_y)
                    bx2 = int(rx2 * scale_x)
                    by2 = int(ry2 * scale_y)
                    bw = bx2 - bx1
                    bh = by2 - by1

                    if self.is_in_watermark_zone(bx1, by1, bw, bh, frame_w, frame_h):
                        continue

                    if self.is_custom_plate_model:
                        if bw >= 20 and bh >= 10:
                            candidate_boxes.append(((bx1, by1, bw, bh), conf, cls_id))
                    else:
                        aspect_ratio = bw / float(bh) if bh > 0 else 0
                        if cls_id in [2, 5, 7] and bw >= 0.06 * frame_w and bh >= 0.06 * frame_h and aspect_ratio >= 0.65:
                            roi_y1 = by1 + int(bh * 0.20)
                            roi_y2 = min(frame_h, by1 + bh)
                            roi_x1 = max(0, bx1 + int(bw * 0.05))
                            roi_x2 = min(frame_w, bx1 + int(bw * 0.95))
                            roi_w = roi_x2 - roi_x1
                            roi_h = roi_y2 - roi_y1
                            if not self.is_in_watermark_zone(roi_x1, roi_y1, roi_w, roi_h, frame_w, frame_h):
                                candidate_boxes.append(((roi_x1, roi_y1, roi_w, roi_h), conf, cls_id))

            if not candidate_boxes:
                return []

            # 2. CHỈ KHI có biển số: chạy mô hình phân loại phương tiện (COCO: 1=xe đạp, 3=xe máy, 2=ô tô, 5=xe khách, 7=xe tải)
            two_wheeler_boxes = []
            automobile_boxes = []
            if self.vehicle_model is not None:
                with self._infer_lock:
                    v_results = self.vehicle_model(
                        infer_frame, imgsz=640, verbose=False, conf=0.15, classes=[1, 2, 3, 5, 7],
                        device=self.device, half=self.use_half
                    )
                for vr in v_results:
                    for vb in vr.boxes:
                        cid = int(vb.cls[0])
                        vx1, vy1, vx2, vy2 = map(float, vb.xyxy[0])
                        vbox = (int(vx1 * scale_x), int(vy1 * scale_y), int(vx2 * scale_x), int(vy2 * scale_y))
                        if cid in [1, 3]:  # xe đạp, xe máy
                            two_wheeler_boxes.append(vbox)
                        elif cid in [2, 5, 7]:  # ô tô, xe buýt, xe tải
                            automobile_boxes.append(vbox)

            for (bx, by, bw, bh), conf, cls_id in candidate_boxes:
                pcx = bx + bw / 2.0
                pcy = by + bh / 2.0

                # RÀNG BUỘC 1: Tuyệt đối loại bỏ nếu biển số nằm trong hoặc gần bất kỳ xe 2 bánh / xe máy nào
                if two_wheeler_boxes and any(self.is_point_in_box(pcx, pcy, mbox, margin=0.35) for mbox in two_wheeler_boxes):
                    continue

                # RÀNG BUỘC 2: Nếu có xe máy xuất hiện và biển số không nằm trong ô tô nào -> Loại bỏ ngay
                if two_wheeler_boxes and automobile_boxes:
                    in_any_auto = any(self.is_point_in_box(pcx, pcy, abox, margin=0.20) for abox in automobile_boxes)
                    if not in_any_auto:
                        continue

                # RÀNG BUỘC 3: Nếu ô tô được phát hiện, ưu tiên biển số của ô tô và loại bỏ biển vuông nhỏ xe máy (aspect_ratio < 1.30)
                if automobile_boxes:
                    in_any_auto = any(self.is_point_in_box(pcx, pcy, abox, margin=0.25) for abox in automobile_boxes)
                    aspect_ratio = bw / float(bh) if bh > 0 else 1.0
                    if not in_any_auto and aspect_ratio < 1.30:
                        continue

                detections.append(PlateDetectionBox((bx, by, bw, bh), conf, cls_id))
        except Exception as e:
            print(f"[YOLOPlateDetector] Lỗi detect: {e}")

        return detections
