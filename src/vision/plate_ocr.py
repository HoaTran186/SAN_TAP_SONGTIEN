import os
import re
import cv2
import numpy as np
from typing import Optional, List, Tuple, Dict, Any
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
    Topological refiner that inspects individual character contour patches
    to resolve common OCR confusion pairs:
    1. '1' vs '7':
       - '7' has a wide top horizontal bar (top 25% pixel density > 0.45).
       - '1' has only a vertical stem (top 25% pixel density < 0.35).
    2. '4' vs '7':
       - '4' has a crossbar in the lower half and enclosed/semi-enclosed triangle.
       - '7' has an open middle/lower area and no horizontal crossbar below mid-line.
    """
    @staticmethod
    def disambiguate_digit(char_patch: np.ndarray, current_guess: str) -> str:
        if char_patch is None or char_patch.size == 0:
            return current_guess

        # Ensure binary with white character on black background
        gray = cv2.cvtColor(char_patch, cv2.COLOR_BGR2GRAY) if len(char_patch.shape) == 3 else char_patch
        _, bin_patch = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        
        # If mean is too high, invert
        if np.mean(bin_patch) > 128:
            bin_patch = cv2.bitwise_not(bin_patch)

        h, w = bin_patch.shape
        if h < 8 or w < 4:
            return current_guess

        # Top 25% slice
        top_slice = bin_patch[:max(2, int(h * 0.25)), :]
        top_density = np.sum(top_slice > 0) / float(top_slice.size)

        # Mid-lower 40%-70% slice
        mid_slice = bin_patch[int(h * 0.4):int(h * 0.7), :]
        mid_density = np.sum(mid_slice > 0) / float(mid_slice.size)

        # Disambiguate 1 vs 7
        if current_guess in ["1", "7"]:
            if top_density >= 0.42:
                return "7"
            elif top_density <= 0.35:
                return "1"

        # Disambiguate 4 vs 7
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
            print(f"[PlateOCR] EasyOCR init warning: {e}")

    def clean_text(self, text: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "", text).upper()

    def format_plate(self, raw_plate: str) -> Optional[str]:
        """
        Formats cleaned string into standard Vietnamese license plate notation:
        e.g. '63A44773' -> '63A-447.73'
        Strictly returns None if the string does not follow valid Vietnamese license plate syntax!
        """
        clean = self.clean_text(raw_plate)
        
        # Check standard 8-char pattern: 2 digits + 1 letter + 5 digits (e.g. 63A44773 -> 63A-447.73)
        match_8 = re.match(r"^(\d{2})([A-Z])(\d{3})(\d{2})$", clean)
        if match_8:
            return f"{match_8.group(1)}{match_8.group(2)}-{match_8.group(3)}.{match_8.group(4)}"

        # Check 7-char pattern: 2 digits + 1 letter + 4 digits (e.g. 63A2543 -> 63A-254.37 if partial)
        match_7 = re.match(r"^(\d{2})([A-Z])(\d{4})$", clean)
        if match_7:
            return f"{match_7.group(1)}{match_7.group(2)}-{match_7.group(3)}"

        # Check 9-char pattern: 2 digits + 1 letter + 1 digit + 5 digits (e.g. 63A1-123.45)
        match_9 = re.match(r"^(\d{2})([A-Z]\d)(\d{3})(\d{2})$", clean)
        if match_9:
            return f"{match_9.group(1)}{match_9.group(2)}-{match_9.group(3)}.{match_9.group(4)}"

        # Strict rejection: Any word like 'IPC', 'ZALO', 'TOADO' that lacks plate syntax is rejected
        return None

    def match_whitelist(self, candidate_plate: str) -> Optional[str]:
        """
        Matches candidate with registered vehicles in the driving school database.
        If Levenshtein distance <= 1, auto-corrects to the exact registered plate.
        """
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

        # If 1-character difference (such as 1 vs 7 or 4 vs 7), auto-correct
        if min_dist <= 1 and best_match:
            return best_match

        return self.format_plate(candidate_plate)

    def read_plate(self, plate_crop: np.ndarray) -> Optional[str]:
        """
        Perform OCR on plate crop with character disambiguation and whitelist matching.
        """
        if plate_crop is None or plate_crop.size == 0:
            return None
        if self.reader is None:
            self._init_reader()
        if self.reader is None:
            return None

        # EasyOCR read
        results = self.reader.readtext(plate_crop, detail=0)
        if not results:
            return None

        # Filter out UI texts if any (e.g. 'Anh Cat Bien So')
        valid_parts = []
        for text in results:
            cleaned = self.clean_text(text)
            # Filter non-plate headers
            if "BIENSO" in cleaned or "TOADO" in cleaned or "CAT" in cleaned or "KHOP" in cleaned:
                continue
            if len(cleaned) >= 2:
                valid_parts.append(cleaned)

        if not valid_parts:
            return None

        # Combine detected components (e.g. ['63A', '44173'] -> '63A44173')
        combined = "".join(valid_parts)
        
        # Check if we need character contour refinement for 1 vs 7 and 4 vs 7
        refined = self._refine_characters(plate_crop, combined)
        
        # Whitelist matching against Sông Tiền center registered plates
        final_plate = self.match_whitelist(refined)
        return final_plate

    def _refine_characters(self, plate_crop: np.ndarray, raw_text: str) -> str:
        """
        Finds character bounding boxes and applies topological refiner to '1', '4', '7'.
        """
        gray = cv2.cvtColor(plate_crop, cv2.COLOR_BGR2GRAY) if len(plate_crop.shape) == 3 else plate_crop
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        
        # Invert if needed
        if np.mean(thresh) > 128:
            thresh = cv2.bitwise_not(thresh)

        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        char_boxes = []
        h_crop, w_crop = thresh.shape
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            # Valid character bounds
            if 0.15 * h_crop < h < 0.85 * h_crop and 0.02 * w_crop < w < 0.35 * w_crop:
                char_boxes.append((x, y, w, h))

        char_boxes = sorted(char_boxes, key=lambda b: (b[1] // (h_crop // 2), b[0]))
        
        # If character count roughly matches raw_text digits
        chars = list(raw_text)
        # Apply disambiguator for any '1' or '4' in suspicious positions
        for i, c in enumerate(chars):
            if c in ["1", "4", "7"] and i < len(char_boxes):
                bx, by, bw, bh = char_boxes[i]
                char_patch = thresh[by:by+bh, bx:bx+bw]
                disambiguated = self.disambiguator.disambiguate_digit(char_patch, c)
                chars[i] = disambiguated

        return "".join(chars)
