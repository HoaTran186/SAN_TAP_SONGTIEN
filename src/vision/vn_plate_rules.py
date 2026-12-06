import re
from typing import List, Optional, Tuple, Dict, Any
from src.database.db_service import db_service

def levenshtein_distance(s1: str, s2: str) -> int:
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row
    return previous_row[-1]

class VietnamPlatePostProcessor:
    """
    Stage 5: Vietnam License Plate Rule-Based Post-Processor
    1. Rejects training school noise ('TAP LAI', 'XE', 'TRUONG', 'IPC').
    2. Enforces structural rules:
       - Positions 0, 1: Digit only (Province: 11-99, Tiền Giang: 63).
       - Position 2: Letter only (Series: A-Z).
       - Positions 3+: Digits only (4 or 5 numbers).
    3. Handles 2-line plates (Row 1: 63A, Row 2: 315.37) and 1-line plates.
    4. Whitelist matching against Sông Tiền database.
    """
    NOISE_WORDS = {
        "TAPLAI", "TAP", "LAI", "XETAPLAI", "XE", "TRUONG", "SONGTIEN",
        "TIEN", "IPC", "BIENSO", "TOADO", "ANHCAT", "KHOP", "CAMERA", "CUA"
    }

    DIGIT_MAP = {
        "O": "0", "D": "0", "Q": "0",
        "I": "1", "L": "1", "T": "1",
        "Z": "7",  # Vietnamese plate font for 7 is frequently read as Z by English OCR
        "E": "3", "J": "3",
        "A": "4",
        "S": "5",
        "G": "6",
        "B": "8",
    }

    LETTER_MAP = {
        "0": "C", "O": "C", "Q": "C",
        "8": "B",
        "4": "A",
        "1": "I",
        "5": "S",
        "6": "G",
    }

    @classmethod
    def clean_token(cls, text: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "", text).upper()

    @classmethod
    def correct_characters_by_position(cls, raw: str) -> str:
        """Applies positional character constraints for standard Vietnamese plates."""
        chars = list(raw)
        n = len(chars)
        if n < 7:
            return raw

        # Pos 0 & 1: Province digits
        for idx in [0, 1]:
            if chars[idx] in cls.DIGIT_MAP:
                chars[idx] = cls.DIGIT_MAP[chars[idx]]

        # Tiền Giang special fix: 'G3' or 'C3' -> '63'
        if chars[0] in ["G", "C", "B"] and chars[1] == "3":
            chars[0] = "6"

        # Pos 2: Series letter (A-Z)
        if chars[2] in cls.LETTER_MAP:
            chars[2] = cls.LETTER_MAP[chars[2]]

        # Check if 4th char is also a letter (e.g. 63LD or 51MD)
        start_digits = 3
        if n >= 8 and chars[3] in ["L", "D", "A", "B", "C"] and chars[2] in ["L", "D"]:
            start_digits = 4

        # Pos start_digits+: Numbers only
        for idx in range(start_digits, n):
            if chars[idx] in cls.DIGIT_MAP:
                chars[idx] = cls.DIGIT_MAP[chars[idx]]

        return "".join(chars)

    def parse_and_format(self, text_tokens: List[str]) -> Optional[str]:
        raw_pieces = []
        for t in text_tokens:
            c = self.clean_token(t)
            if not c or c in self.NOISE_WORDS:
                continue
            # Drop training signs & brand text substrings (e.g. 'TAPLAI', 'TAPLAIL', 'ISUZU', 'TOYOTA')
            if any(noise in c for noise in ["TAP", "LAI", "TRUONG", "SONGTIEN", "ISUZU", "TOYOTA", "VIOS", "IPC"]):
                continue
            raw_pieces.append(c)

        if not raw_pieces:
            return None

        # 0. Strict Motorcycle Rejection Filter:
        # Vietnam motorcycle plates feature:
        # - Top line / Series contains a digit (e.g. 63-B1, 63-B2, 63-K1, 59-P1)
        # - Or single string matching province + letter + digit + 4-5 numbers (63B112345)
        # - Or electric/50cc bike series (e.g. 63AA, 63AB)
        # Automobile plates (car/truck/bus) NEVER have digits in the series!
        for c in raw_pieces:
            c_clean = self.clean_token(c)
            # Row 1 of standard motorcycle: 2 digits + 1 letter + 1 digit (e.g. 63B1, 63B2, 63K1, 59P1)
            if re.match(r"^\d{2}[A-Z]\d$", c_clean):
                return None
            # Standalone series token with digit (e.g. B1, B2, K1, S1, A1, B9): NEVER EXISTS ON AUTOMOBILES!
            if re.match(r"^[A-Z]\d$", c_clean):
                return None
            # Single-line motorcycle: 2 digits + 1 letter + 1 digit + 5 digits (e.g. 63B112345 has B1 + 5 digits = 9 chars)
            if re.match(r"^\d{2}[A-Z]\d{6}$", c_clean):
                return None
            # Motorcycle 50cc / electric 2-letter series: AD, AA, AB, AC, AF, MD, etc. (Automobiles only use LD, DA, KT)
            if re.match(r"^\d{2}(?!(LD|DA|KT))[A-Z]{2}$", c_clean):
                return None
            if re.match(r"^(AD|AA|AB|AC|AF|MD)$", c_clean):
                return None
            if re.match(r"^\d{2}(?!(LD|DA|KT))[A-Z]{2}\d{4,5}$", c_clean):
                return None

        # 1. Single complete token (Automobiles only - strictly 5-digit format: XXY-XXX.XX)
        for c in raw_pieces:
            fixed = self.correct_characters_by_position(c)
            # Re-check motorcycle after positional correction (9 chars with 6 trailing digits)
            if re.match(r"^\d{2}[A-Z]\d{6}$", fixed):
                return None
            # 8-char: 63A44773 -> 63A-447.73
            m8 = re.match(r"^(\d{2})([A-Z])(\d{3})(\d{2})$", fixed)
            if m8:
                return f"{m8.group(1)}{m8.group(2)}-{m8.group(3)}.{m8.group(4)}"
            # 9-char: ONLY valid automobile special series (LD: liên doanh, DA: dự án, KT: kinh tế)
            m9 = re.match(r"^(\d{2})(LD|DA|KT)(\d{3})(\d{2})$", fixed)
            if m9:
                return f"{m9.group(1)}{m9.group(2)}-{m9.group(3)}.{m9.group(4)}"

        # 2. 2-line plate: Part 1 is Automobile Province+Series (e.g. 63A, 63B, 63C, 63LD), Part 2 is 5 Digits (31537)
        p1, p2 = None, None
        for c in raw_pieces:
            c_fixed = self.clean_token(c)
            # Automobile series is ONLY 1 letter (A-Z) or LD/DA/KT. Never ends with a digit!
            if re.match(r"^[0-9GgCcBb]{1}[0-9]{1}([A-Za-z]|LD|DA|KT)$", c_fixed, re.IGNORECASE) and not p1:
                # Reject 2-letter non-automobile series (e.g. 63AD, 63AA)
                m2 = re.match(r"^[0-9]{2}([A-Za-z]{2})$", c_fixed)
                if m2 and m2.group(1).upper() not in ["LD", "DA", "KT"]:
                    continue
                # Correct province digits
                p1 = self.correct_characters_by_position(c_fixed + "00000")[:len(c_fixed)]
            elif re.match(r"^[0-9OoSsZz]{5}$", c_fixed) and not p2:
                # Correct digits (strictly 5 digits)
                corrected_digits = "".join([self.DIGIT_MAP.get(ch, ch) for ch in c_fixed])
                p2 = corrected_digits

        if p1 and p2:
            return f"{p1}-{p2[:3]}.{p2[3:]}"

        # 3. 3-part: province ('63') + series ('A' or 'LD') + 5 digits ('31537')
        for i in range(len(raw_pieces) - 1):
            if re.match(r"^\d{2}$", raw_pieces[i]):
                s_token = raw_pieces[i+1]
                # Reject motorcycle series tokens with numbers (e.g. B1, K1) or 50cc series (e.g. AD, AA)
                if re.match(r"^[A-Z]\d$", s_token) or re.match(r"^(AD|AA|AB|AC|AF|MD)$", s_token):
                    return None
                if re.match(r"^([A-Z]|LD|DA|KT)$", s_token):
                    joined_p1 = raw_pieces[i] + s_token
                    for j in range(len(raw_pieces)):
                        if j not in (i, i+1) and re.match(r"^\d{5}$", raw_pieces[j]):
                            p2 = raw_pieces[j]
                            return f"{joined_p1}-{p2[:3]}.{p2[3:]}"

        return None

    @classmethod
    def is_valid_vietnamese_car_plate(cls, plate_str: Optional[str]) -> bool:
        """
        Kiểm tra TUYỆT ĐỐI chuẩn định dạng biển số xe ô tô Việt Nam 5 số hiện hành:
        Số số - Chữ - Số số số . Số số (Ví dụ: 63A-721.41, 63A-315.37)
        - 2 chữ số mã tỉnh: từ 11 đến 99
        - Sê-ri ô tô: đúng 1 chữ cái [A-Z] hoặc [LD, DA, KT]
        - Dấu nối '-'
        - Dãy số: Bắt buộc đúng 5 chữ số dạng XXX.XX (loại bỏ hoàn toàn trường hợp đọc thiếu thành 4 số)
        """
        if not plate_str or not isinstance(plate_str, str):
            return False
        pattern = r"^(1[1-9]|[2-9][0-9])([A-Z]|LD|DA|KT)-\d{3}\.\d{2}$"
        return bool(re.match(pattern, plate_str))

    def match_whitelist(self, candidate_plate: str) -> str:
        """Snaps candidate plate to registered Sông Tiền plates if edit distance <= 2."""
        registered = db_service.get_registered_plates()
        clean_cand = self.clean_token(candidate_plate)

        best_match = None
        min_dist = 999

        for reg in registered:
            clean_reg = self.clean_token(reg)
            dist = levenshtein_distance(clean_cand, clean_reg)
            if dist < min_dist:
                min_dist = dist
                best_match = reg

        # Only snap if edit distance is <= 1 (single character error like 7 vs 1, 0 vs 8)
        # Never snap if dist >= 2 to prevent changing one distinct car plate into another!
        if min_dist <= 1 and best_match:
            return best_match

        return candidate_plate

    def process(self, raw_tokens: List[str]) -> Optional[str]:
        """Full Stage 5 pipeline: Parse -> Format -> Self-Learning Correction -> Whitelist Match -> Strict Validation."""
        parsed = self.parse_and_format(raw_tokens)
        if not parsed:
            return None

        # Ưu tiên áp dụng quy tắc tự học từ các lần người dùng sửa tay trước đó
        learned = db_service.get_plate_correction(parsed)
        if learned:
            candidate = learned
        else:
            candidate = self.match_whitelist(parsed)

        # Bắt buộc đúng 100% định dạng biển số ô tô Việt Nam mới công nhận
        if self.is_valid_vietnamese_car_plate(candidate):
            return candidate
        return None

vn_plate_rules = VietnamPlatePostProcessor()
