import os
import re
import warnings
import cv2
import numpy as np

warnings.filterwarnings("ignore", message=".*pin_memory.*")
warnings.filterwarnings("ignore", category=UserWarning, module="torch")
from typing import Optional, List, Tuple
from src.config import settings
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

class CharacterDisambiguator:
    """
    Topological refiner that disambiguates:
    - '1' vs '7' (checks top horizontal bar density)
    - '4' vs '7' (checks middle crossbar and closed triangle)
    """
    @staticmethod
    def disambiguate_digit(char_patch: np.ndarray, current_guess: str) -> str:
        if char_patch is None or char_patch.size == 0:
            return current_guess

        gray = cv2.cvtColor(char_patch, cv2.COLOR_BGR2GRAY) if len(char_patch.shape) == 3 else char_patch
        _, bin_patch = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        if np.mean(bin_patch) > 128:
            bin_patch = cv2.bitwise_not(bin_patch)

        h, w = bin_patch.shape
        if h < 8 or w < 4:
            return current_guess

        top_slice = bin_patch[:max(2, int(h * 0.25)), :]
        top_density = np.sum(top_slice > 0) / float(top_slice.size)

        mid_slice = bin_patch[int(h * 0.4):int(h * 0.7), :]
        mid_density = np.sum(mid_slice > 0) / float(mid_slice.size)

        if current_guess in ["1", "7"]:
            if top_density >= 0.42:
                return "7"
            elif top_density <= 0.35:
                return "1"

        if current_guess in ["4", "7"]:
            if top_density >= 0.45 and mid_density < 0.28:
                return "7"
            elif top_density < 0.38 and mid_density >= 0.28:
                return "4"

        return current_guess

class PlateOCR:
    def __init__(self, model_dir: str = settings.MODELS_DIR):
        self.model_dir = model_dir
        self.reader = None
        self.disambiguator = CharacterDisambiguator()
        try:
            import torch
            torch.set_num_threads(2)
        except Exception:
            pass

    def _init_reader(self):
        if self.reader is not None:
            return
        try:
            import easyocr
            user_net_dir = os.path.join(self.model_dir, "user_network")
            os.makedirs(user_net_dir, exist_ok=True)
            self.reader = easyocr.Reader(
                ["en"],
                model_storage_directory=self.model_dir,
                user_network_directory=user_net_dir,
                download_enabled=False,
                gpu=False
            )
        except Exception as e:
            print(f"[PlateOCR] EasyOCR init note: {e}")

    def format_plate(self, raw_plate: str) -> Optional[str]:
        """Backwards compatible helper for single-string plate validation."""
        return self.parse_vietnamese_plate([raw_plate])

    def clean_text(self, text: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "", text).upper()

    def parse_vietnamese_plate(self, texts: List[str]) -> Optional[str]:
        """
        Parses raw OCR text fragments into standard Vietnamese license plate format:
        Handles:
        - 1-line: '63A-315.37', '63A44773', '63B-1234'
        - 2-line: ['63A', '315.37'], ['63A', '31537']
        - Noise rejection: 'TAP LAI', 'XE TAP LAI', 'TRUONG SONG TIEN', 'IPC'
        - Common OCR misreads: 'G3A' -> '63A', 'b3' -> '63'
        """
        NOISE = {
            'TAPLAI', 'TAP', 'LAI', 'XETAPLAI', 'XE', 'TRUONG', 'SONGTIEN',
            'TIEN', 'IPC', 'BIENSO', 'TOADO', 'ANHCAT', 'KHOP', 'CAMERA', 'CUA'
        }

        raw_pieces = []
        for t in texts:
            c = self.clean_text(t)
            if not c or c in NOISE:
                continue
            # Normalize common leading OCR misreads on Tiền Giang 63 province code
            if len(c) >= 3 and c[0] in ['G', 'C', 'B'] and c[1] == '3':
                c = '6' + c[1:]
            raw_pieces.append(c)

        if not raw_pieces:
            return None

        # 1. Single complete plate string
        for c in raw_pieces:
            # 8-char: 63A12345 -> 63A-123.45
            m8 = re.match(r"^(\d{2})([A-Z])(\d{3})(\d{2})$", c)
            if m8:
                return f"{m8.group(1)}{m8.group(2)}-{m8.group(3)}.{m8.group(4)}"
            # 7-char: 63A1234 -> 63A-1234
            m7 = re.match(r"^(\d{2})([A-Z])(\d{4})$", c)
            if m7:
                return f"{m7.group(1)}{m7.group(2)}-{m7.group(3)}"
            # 9-char: 63LD12345 or 63A112345
            m9 = re.match(r"^(\d{2})([A-Z]{1,2}\d?)(\d{3})(\d{2})$", c)
            if m9:
                return f"{m9.group(1)}{m9.group(2)}-{m9.group(3)}.{m9.group(4)}"

        # 2. 2-part plate (Line 1: province+series, Line 2: digits)
        p1 = None
        p2 = None
        for c in raw_pieces:
            if re.match(r"^\d{2}[A-Z]{1,2}\d?$", c) and not p1:
                p1 = c
            elif re.match(r"^\d{4,5}$", c) and not p2:
                p2 = c

        if p1 and p2:
            if len(p2) == 5:
                return f"{p1}-{p2[:3]}.{p2[3:]}"
            else:
                return f"{p1}-{p2}"

        # 3. 3-part: province ('63') + series ('A') + digits ('31537')
        for i in range(len(raw_pieces) - 1):
            if re.match(r"^\d{2}$", raw_pieces[i]) and re.match(r"^[A-Z]{1,2}$", raw_pieces[i+1]):
                joined_p1 = raw_pieces[i] + raw_pieces[i+1]
                for j in range(len(raw_pieces)):
                    if j not in (i, i+1) and re.match(r"^\d{4,5}$", raw_pieces[j]):
                        p2 = raw_pieces[j]
                        if len(p2) == 5:
                            return f"{joined_p1}-{p2[:3]}.{p2[3:]}"
                        else:
                            return f"{joined_p1}-{p2}"

        return None

    def match_whitelist(self, candidate_plate: str) -> Optional[str]:
        registered = db_service.get_registered_plates()
        clean_cand = self.clean_text(candidate_plate)

        best_match = None
        min_dist = 999

        for reg in registered:
            clean_reg = self.clean_text(reg)
            dist = levenshtein_distance(clean_cand, clean_reg)
            if dist < min_dist:
                min_dist = dist
                best_match = reg

        # Snap to registered plate if within edit distance 2
        if min_dist <= 2 and best_match:
            return best_match

        return candidate_plate

    def read_plate(self, plate_crop: np.ndarray) -> Optional[str]:
        if plate_crop is None or plate_crop.size == 0:
            return None
        if self.reader is None:
            self._init_reader()
        if self.reader is None:
            return None

        # Preprocessing: upscale small crops for better CRAFT text recognition
        h, w = plate_crop.shape[:2]
        if w < 140 or h < 50:
            scale = max(1.8, 160.0 / max(1, w))
            target_w = int(w * scale)
            target_h = int(h * scale)
            processed = cv2.resize(plate_crop, (target_w, target_h), interpolation=cv2.INTER_CUBIC)
        else:
            processed = plate_crop

        results = self.reader.readtext(processed, detail=1)
        if not results:
            return None

        raw_texts = [r[1] for r in results if r[2] > 0.12]
        parsed = self.parse_vietnamese_plate(raw_texts)
        if parsed:
            final_plate = self.match_whitelist(parsed)
            return final_plate

        return None
