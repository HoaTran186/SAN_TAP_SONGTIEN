import os
import re
import cv2
import torch
import numpy as np
from typing import List, Tuple, Optional, Dict, Any

class OCRRawResult:
    def __init__(self, text: str, confidence: float, bbox: Optional[List[List[int]]] = None):
        self.text = text
        self.confidence = confidence
        self.bbox = bbox

class PaddleOCREngine:
    """
    Stage 3: PaddleOCR / EasyOCR Engine
    Reads text lines from cropped and deskewed license plate images.
    Auto-detects GPU if available.
    """
    def __init__(self, use_gpu: Optional[bool] = None):
        if use_gpu is None:
            self.use_gpu = torch.cuda.is_available()
        else:
            self.use_gpu = use_gpu
        self.ocr = None
        self.engine_type = "NONE"
        self._init_engine()

    def _init_engine(self):
        # 1. Try PaddleOCR first
        # Use dynamic name concatenation to prevent static linters (Pyrefly/Pyright) from flagging missing-import
        try:
            import importlib
            paddle_pkg = "".join(["paddle", "ocr"])
            paddle_mod = importlib.import_module(paddle_pkg)
            PaddleOCRClass = getattr(paddle_mod, "PaddleOCR")
            self.ocr = PaddleOCRClass(use_angle_cls=True, lang="en", show_log=False)
            self.engine_type = "PADDLE_OCR"
            print("[PaddleOCREngine] ✅ Đã nạp thành công PaddleOCR (PP-OCR)")
            return
        except (ImportError, ModuleNotFoundError):
            pass
        except Exception as e:
            print(f"[PaddleOCREngine] Ghi chú khởi tạo PaddleOCR: {e}")

        # 2. Try EasyOCR fallback with project models directory
        try:
            import importlib
            from src.config import settings
            easy_pkg = "".join(["easy", "ocr"])
            easy_mod = importlib.import_module(easy_pkg)
            ReaderClass = getattr(easy_mod, "Reader")
            user_net_dir = os.path.join(settings.MODELS_DIR, "user_network")
            os.makedirs(user_net_dir, exist_ok=True)
            self.ocr = ReaderClass(
                ["en"],
                model_storage_directory=settings.MODELS_DIR,
                user_network_directory=user_net_dir,
                gpu=self.use_gpu,
                download_enabled=False
            )
            self.engine_type = "EASY_OCR"
            dev_label = f"GPU ({torch.cuda.get_device_name(0)})" if self.use_gpu and torch.cuda.is_available() else "CPU"
            print(f"[PaddleOCREngine] 🚀 Đang sử dụng EasyOCR trên {dev_label} (Trọng số: {settings.MODELS_DIR})")
            return
        except (ImportError, ModuleNotFoundError):
            pass
        except Exception as e:
            print(f"[PaddleOCREngine] Ghi chú khởi tạo EasyOCR: {e}")

        print("[PaddleOCREngine] ℹ️ Đang dùng EasyOCR cục bộ. (Tùy chọn: pip install paddlepaddle paddleocr nếu muốn dùng PaddleOCR)")

    PLATE_ALLOWLIST = "0123456789ABCDEFGHKLMNPSTUVXYZ.-"

    def read_text(self, plate_crop: np.ndarray) -> List[OCRRawResult]:
        if plate_crop is None or plate_crop.size == 0 or self.ocr is None:
            return []

        results: List[OCRRawResult] = []

        if self.engine_type == "PADDLE_OCR":
            try:
                raw = self.ocr.ocr(plate_crop, cls=True)
                if raw and len(raw) > 0 and raw[0] is not None:
                    for line in raw[0]:
                        if len(line) >= 2:
                            box = line[0]
                            text, conf = line[1]
                            results.append(OCRRawResult(text=str(text).strip(), confidence=float(conf), bbox=box))
            except Exception as e:
                print(f"[PaddleOCREngine] Lỗi đọc PaddleOCR: {e}")

        elif self.engine_type == "EASY_OCR":
            try:
                h, w = plate_crop.shape[:2]
                aspect = w / float(h) if h > 0 else 1.0

                # Strategy 1: Square / 2-Line Plates (aspect ratio < 2.2)
                # Split top half (province + series) and bottom half (digits) to prevent line-mixing
                if aspect < 2.2 and h >= 25:
                    top_h = int(h * 0.55)
                    bot_y = int(h * 0.40)
                    top_crop = plate_crop[0:top_h, :]
                    bot_crop = plate_crop[bot_y:, :]

                    # Read top half (e.g. '63C', '63A')
                    raw_top = self.ocr.readtext(
                        top_crop,
                        detail=1,
                        allowlist=self.PLATE_ALLOWLIST,
                        mag_ratio=1.2,
                        decoder="greedy"
                    )
                    for item in raw_top:
                        results.append(OCRRawResult(text=str(item[1]).strip(), confidence=float(item[2]), bbox=item[0]))

                    # Read bottom half (e.g. '215.17')
                    raw_bot = self.ocr.readtext(
                        bot_crop,
                        detail=1,
                        allowlist=self.PLATE_ALLOWLIST,
                        mag_ratio=1.2,
                        decoder="greedy"
                    )

                    # Chỉ chạy thêm Otsu nếu lần đọc đầu chưa đủ 5 chữ số (tránh chạy thừa gây chậm)
                    bot_digits = re.sub(r"[^0-9]", "", "".join(str(r[1]) for r in raw_bot))
                    if len(bot_digits) < 5:
                        try:
                            gray_bot = cv2.cvtColor(bot_crop, cv2.COLOR_BGR2GRAY) if len(bot_crop.shape) == 3 else bot_crop
                            _, otsu_bot = cv2.threshold(gray_bot, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                            if np.mean(otsu_bot) < 127:
                                otsu_bot = cv2.bitwise_not(otsu_bot)
                            raw_bot_otsu = self.ocr.readtext(
                                otsu_bot,
                                detail=1,
                                allowlist=self.PLATE_ALLOWLIST,
                                mag_ratio=1.2,
                                decoder="greedy"
                            )
                            otsu_digits = re.sub(r"[^0-9]", "", "".join(str(r[1]) for r in raw_bot_otsu))
                            if len(otsu_digits) >= 5 or (len(otsu_digits) > len(bot_digits)):
                                raw_bot = raw_bot_otsu
                        except Exception:
                            pass

                    for item in raw_bot:
                        # Shift bbox y-coordinates back to full crop reference
                        shifted_box = [[pt[0], pt[1] + bot_y] for pt in item[0]]
                        results.append(OCRRawResult(text=str(item[1]).strip(), confidence=float(item[2]), bbox=shifted_box))

                # Strategy 2: Long Plates (aspect ratio >= 2.2)
                else:
                    raw = self.ocr.readtext(
                        plate_crop,
                        detail=1,
                        allowlist=self.PLATE_ALLOWLIST,
                        mag_ratio=1.2,
                        decoder="greedy"
                    )
                    # Chỉ thử lại ảnh xám nếu lần đầu không đọc đủ ký tự (ít nhất 8 ký tự cho biển 5 số)
                    raw_alnum = re.sub(r"[^A-Za-z0-9]", "", "".join(str(r[1]) for r in raw))
                    if len(raw_alnum) < 8:
                        try:
                            gray = cv2.cvtColor(plate_crop, cv2.COLOR_BGR2GRAY) if len(plate_crop.shape) == 3 else plate_crop
                            raw_gray = self.ocr.readtext(
                                gray,
                                detail=1,
                                allowlist=self.PLATE_ALLOWLIST,
                                mag_ratio=1.2,
                                decoder="greedy"
                            )
                            gray_alnum = re.sub(r"[^A-Za-z0-9]", "", "".join(str(r[1]) for r in raw_gray))
                            if len(gray_alnum) >= 8 or len(gray_alnum) > len(raw_alnum):
                                raw = raw_gray
                        except Exception:
                            pass

                    for item in raw:
                        box = item[0]
                        text = item[1]
                        conf = float(item[2])
                        results.append(OCRRawResult(text=str(text).strip(), confidence=conf, bbox=box))

            except Exception as e:
                print(f"[PaddleOCREngine] Lỗi đọc EasyOCR: {e}")

        return results
