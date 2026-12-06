import re
import socket
import cv2
import numpy as np
from typing import Dict, Any, Optional


def get_lan_ip() -> str:
    """Phát hiện địa chỉ IP mạng LAN thực tế của máy chủ để điện thoại quét QR truy cập được."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # Không gửi gói tin thực tế, chỉ dùng bảng định tuyến OS để lấy IP LAN chính
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    finally:
        try:
            s.close()
        except Exception:
            pass

    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def _format_vn_date(raw_date: str) -> str:
    """Chuyển đổi chuỗi ngày DDMMYYYY trên mã QR CCCD sang DD/MM/YYYY."""
    d = re.sub(r"[^0-9]", "", raw_date or "")
    if len(d) == 8:
        return f"{d[0:2]}/{d[2:4]}/{d[4:8]}"
    return (raw_date or "").strip()


def parse_vietnam_cccd_qr(raw_text: str) -> Dict[str, Any]:
    """
    Phân tích chuỗi mã QR chuẩn của thẻ CCCD gắn chip Việt Nam:
    Định dạng Bộ Công An:
        Số_CCCD|Số_CMND_cũ|Họ_và_Tên|Ngày_sinh(DDMMYYYY)|Giới_tính|Địa_chỉ_thường_trú|Ngày_cấp(DDMMYYYY)
    Ví dụ:
        082095001234|312123456|Nguyễn Văn A|15051995|Nam|Mỹ Tho, Tiền Giang|10012022
        082095001234||Nguyễn Văn A|15051995|Nam|Mỹ Tho, Tiền Giang|10012022
    """
    if not raw_text or not isinstance(raw_text, str):
        return {"valid": False, "error": "Dữ liệu mã QR trống."}

    cleaned = raw_text.strip()
    parts = [p.strip() for p in cleaned.split("|")]

    if len(parts) < 3:
        return {
            "valid": False,
            "error": "Mã QR không đúng định dạng CCCD Việt Nam (thiếu dấu phân cách '|').",
            "raw_qr": cleaned,
        }

    cccd = re.sub(r"[^0-9]", "", parts[0])
    if len(cccd) not in (9, 12):
        return {
            "valid": False,
            "error": f"Số CCCD không hợp lệ ('{parts[0]}'). Số CCCD phải gồm 12 chữ số (hoặc CMND 9 số).",
            "raw_qr": cleaned,
        }

    old_cmnd = parts[1] if len(parts) > 1 else ""
    full_name = parts[2] if len(parts) > 2 else ""
    dob = _format_vn_date(parts[3]) if len(parts) > 3 else ""
    gender = parts[4] if len(parts) > 4 else ""
    address = parts[5] if len(parts) > 5 else ""
    issue_date = _format_vn_date(parts[6]) if len(parts) > 6 else ""

    if not full_name:
        return {
            "valid": False,
            "error": "Không đọc được Họ và Tên từ mã QR CCCD.",
            "raw_qr": cleaned,
        }

    return {
        "valid": True,
        "cccd": cccd,
        "old_cmnd": old_cmnd,
        "full_name": full_name,
        "dob": dob,
        "gender": gender,
        "address": address,
        "issue_date": issue_date,
        "raw_qr": cleaned,
    }


def decode_qr_from_image_bytes(image_bytes: bytes) -> Optional[str]:
    """
    Giải mã QR từ ảnh chụp thẻ CCCD bằng OpenCV QRCodeDetector (đa chiến lược:
    ảnh gốc, thu nhỏ, góc trên bên phải thẻ CCCD, tăng tương phản CLAHE và phân ngưỡng Otsu).
    """
    if not image_bytes:
        return None

    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        return None

    detector = cv2.QRCodeDetector()

    def _try_decode(candidate: np.ndarray) -> Optional[str]:
        try:
            text, _, _ = detector.detectAndDecode(candidate)
            if text and text.strip():
                return text.strip()
        except Exception:
            pass
        return None

    # 1. Thử ảnh gốc (hoặc thu về tối đa 1600px để tránh quá lớn)
    h, w = img.shape[:2]
    work = img
    if max(h, w) > 1600:
        scale = 1600.0 / float(max(h, w))
        work = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

    candidates = [work]

    # 2. Thử phiên bản thu nhỏ hơn (800px) - QRCodeDetector đôi khi nhạy hơn ở độ phân giải vừa
    wh, ww = work.shape[:2]
    if max(wh, ww) > 900:
        s2 = 900.0 / float(max(wh, ww))
        candidates.append(cv2.resize(work, (int(ww * s2), int(wh * s2)), interpolation=cv2.INTER_AREA))

    # 3. Cắt góc trên bên phải (nơi đặt mã QR trên thẻ CCCD gắn chip Việt Nam)
    top_right = work[0:int(wh * 0.55), int(ww * 0.45):ww]
    if top_right.size > 0:
        candidates.append(top_right)
        candidates.append(cv2.resize(top_right, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC))

    # 4. Ảnh xám + CLAHE + Otsu trên ảnh chính và góc trên phải
    for base in [work, top_right]:
        if base is None or base.size == 0:
            continue
        gray = cv2.cvtColor(base, cv2.COLOR_BGR2GRAY)
        candidates.append(gray)
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
        candidates.append(clahe)
        _, otsu = cv2.threshold(clahe, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        candidates.append(otsu)

    for cand in candidates:
        res = _try_decode(cand)
        if res:
            return res

    return None
