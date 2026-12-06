import time
import threading
from typing import Dict, Tuple

class PlateCooldownManager:
    """
    Thread-safe Cooldown Manager
    Suppresses duplicate ANPR scans for the same vehicle plate within a cooldown window (default 45s).
    """
    def __init__(self, cooldown_seconds: float = 45.0):
        self.cooldown_seconds = cooldown_seconds
        self._last_seen: Dict[str, float] = {}
        self._lock = threading.Lock()

    @staticmethod
    def normalize_plate(plate: str) -> str:
        return plate.replace("-", "").replace(".", "").replace(" ", "").upper()

    def is_on_cooldown(self, plate: str, now: float = None) -> Tuple[bool, float]:
        current_time = now if now is not None else time.time()
        norm = self.normalize_plate(plate)

        with self._lock:
            # 1. Exact match against active cooldown window
            last_time = self._last_seen.get(norm)
            if last_time is not None:
                elapsed = current_time - last_time
                if elapsed < self.cooldown_seconds:
                    remaining = self.cooldown_seconds - elapsed
                    return True, remaining

            # 2. Fuzzy flicker suppression:
            # If a plate with matching province/series and edit distance <= 2
            # was recorded within the last 30 seconds, suppress duplicate capture of the same vehicle.
            for seen_norm, seen_time in self._last_seen.items():
                elapsed = current_time - seen_time
                if elapsed < 30.0 and len(norm) == len(seen_norm):
                    diffs = sum(1 for a, b in zip(norm, seen_norm) if a != b)
                    # If province and series match (e.g. first 3 chars like '63C' or '63A') and diffs <= 2
                    if norm[:3] == seen_norm[:3] and diffs <= 2:
                        return True, 30.0 - elapsed
                    elif diffs <= 1:
                        return True, 25.0 - elapsed

            return False, 0.0

    def record_capture(self, plate: str, now: float = None):
        current_time = now if now is not None else time.time()
        norm = self.normalize_plate(plate)
        with self._lock:
            self._last_seen[norm] = current_time

    def reset_cooldown(self, plate: str):
        norm = self.normalize_plate(plate)
        with self._lock:
            if norm in self._last_seen:
                del self._last_seen[norm]

    def clear(self):
        with self._lock:
            self._last_seen.clear()
