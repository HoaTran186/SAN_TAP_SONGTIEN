import time
import threading
import re
from typing import Dict, Tuple, Optional

class PlateCooldownManager:
    """
    Manages suppression windows for captured license plates.
    Rule: When a plate is captured, suppress re-captures for a duration
    between 30s and 60s (default 45s). After this window passes, the plate
    can be captured again normally.
    """
    def __init__(self, cooldown_seconds: float = 45.0):
        self.cooldown_seconds = cooldown_seconds
        self._history: Dict[str, float] = {}  # normalized_plate -> last_captured_timestamp
        self._lock = threading.Lock()

    def _normalize(self, plate: str) -> str:
        return re.sub(r"[^A-Za-z0-9]", "", plate).upper()

    def is_on_cooldown(self, plate: str, current_time: Optional[float] = None) -> Tuple[bool, float]:
        """
        Check if plate is currently in the cooldown window.
        Returns:
            (is_suppressed, remaining_seconds)
        """
        norm = self._normalize(plate)
        now = current_time if current_time is not None else time.time()
        
        with self._lock:
            last_time = self._history.get(norm)
            if last_time is None:
                return False, 0.0
            
            elapsed = now - last_time
            if elapsed < self.cooldown_seconds:
                remaining = self.cooldown_seconds - elapsed
                return True, remaining
            else:
                # Cooldown expired!
                return False, 0.0

    def record_capture(self, plate: str, capture_time: Optional[float] = None):
        """Mark plate as captured at the given timestamp."""
        norm = self._normalize(plate)
        now = capture_time if capture_time is not None else time.time()
        with self._lock:
            self._history[norm] = now

    def clear(self):
        with self._lock:
            self._history.clear()

    def set_cooldown_seconds(self, seconds: float):
        with self._lock:
            self.cooldown_seconds = max(10.0, float(seconds))
