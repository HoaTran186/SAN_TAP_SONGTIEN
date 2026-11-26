import time
import threading
import re
from typing import Dict, Tuple, Optional

class PlateCooldownManager:
    """
    Suppresses duplicate detections of the same vehicle plate
    within a cooldown window (default 45s) while the vehicle is passing.
    """
    def __init__(self, cooldown_seconds: float = 45.0):
        self.cooldown_seconds = cooldown_seconds
        self._history: Dict[str, float] = {}
        self._lock = threading.Lock()

    def _normalize(self, plate: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "", plate).upper()

    def is_on_cooldown(self, plate: str, current_time: Optional[float] = None) -> Tuple[bool, float]:
        norm = self._normalize(plate)
        now = current_time if current_time is not None else time.time()
        
        with self._lock:
            last_time = self._history.get(norm)
            if last_time is None:
                return False, 0.0
            elapsed = now - last_time
            if elapsed < self.cooldown_seconds:
                return True, self.cooldown_seconds - elapsed
            return False, 0.0

    def record_capture(self, plate: str, capture_time: Optional[float] = None):
        norm = self._normalize(plate)
        now = capture_time if capture_time is not None else time.time()
        with self._lock:
            self._history[norm] = now

    def clear(self):
        with self._lock:
            self._history.clear()
