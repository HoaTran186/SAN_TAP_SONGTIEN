import json
import re
from typing import Optional, Tuple, List, Dict, Any
import cv2
import numpy as np

class QRScanResult:
    def __init__(self, raw_text: str, role: str, code: str, points: Optional[np.ndarray] = None):
        self.raw_text = raw_text.strip()
        self.role = role  # 'TEACHER', 'STUDENT', or 'UNKNOWN'
        self.code = code.strip().upper()
        self.points = points

    def __repr__(self):
        return f"<QRScanResult role={self.role} code={self.code}>"

class QRScanner:
    def __init__(self):
        self.detector = cv2.QRCodeDetector()

    def scan_frame(self, frame: np.ndarray) -> List[QRScanResult]:
        """
        Detect and decode all QR codes in the given frame.
        """
        if frame is None or frame.size == 0:
            return []

        results = []
        try:
            # OpenCV multi-QR detection
            retval, decoded_info, points, _ = self.detector.detectAndDecodeMulti(frame)
            if retval and decoded_info:
                for idx, text in enumerate(decoded_info):
                    if text:
                        pt = points[idx] if points is not None and len(points) > idx else None
                        parsed = self.parse_payload(text, pt)
                        if parsed:
                            results.append(parsed)
            else:
                # Fallback to single QR
                text, pt, _ = self.detector.detectAndDecode(frame)
                if text:
                    parsed = self.parse_payload(text, pt)
                    if parsed:
                        results.append(parsed)
        except Exception as e:
            # OpenCV QR detector error resilience
            pass

        return results

    def parse_payload(self, text: str, points: Optional[np.ndarray] = None) -> QRScanResult:
        """
        Parse raw QR string to determine if it is a Teacher (GV) or Student (HV).
        Accepts:
        - Prefixes: 'GV-xxxx', 'GV_xxxx', 'HV-xxxx', 'HV_xxxx'
        - JSON: {"role": "teacher", "code": "GV-01"}
        """
        text_clean = text.strip()
        
        # Check JSON format
        if text_clean.startswith("{") and text_clean.endswith("}"):
            try:
                data = json.loads(text_clean)
                role_val = str(data.get("role", "")).upper()
                code_val = str(data.get("code", "")).upper()
                if "TEACHER" in role_val or "GV" in role_val or code_val.startswith("GV"):
                    return QRScanResult(text_clean, "TEACHER", code_val, points)
                elif "STUDENT" in role_val or "HV" in role_val or code_val.startswith("HV"):
                    return QRScanResult(text_clean, "STUDENT", code_val, points)
            except Exception:
                pass

        # Check String prefix patterns
        upper = text_clean.upper()
        if re.search(r"\bGV[-_]?\d+", upper) or upper.startswith("GV"):
            # Teacher
            match = re.search(r"GV[-_]?\d+", upper)
            code = match.group(0) if match else upper
            return QRScanResult(text_clean, "TEACHER", code, points)
        elif re.search(r"\bHV[-_]?\d+", upper) or upper.startswith("HV"):
            # Student
            match = re.search(r"HV[-_]?\d+", upper)
            code = match.group(0) if match else upper
            return QRScanResult(text_clean, "STUDENT", code, points)

        return QRScanResult(text_clean, "UNKNOWN", text_clean, points)
