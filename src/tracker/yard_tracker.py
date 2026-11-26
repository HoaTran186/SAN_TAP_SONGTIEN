import time
from typing import Dict, Any, Optional, Callable, List
from datetime import datetime
from src.config import settings
from src.database.db_service import db_service
from src.vision.plate_cooldown import PlateCooldownManager

class YardTracker:
    """
    Coordinates vehicle entry and exit tracking:
    - CAM_IN detection -> Records Entry (in_time), sets status='IN_YARD'
    - CAM_OUT detection -> Records Exit (out_time), computes duration, sets status='COMPLETED'
    - Manages 45s cooldown per plate
    - Emits event to subscribers (WebSocket)
    """
    def __init__(self, cooldown_manager: Optional[PlateCooldownManager] = None):
        self.cooldown_mgr = cooldown_manager or PlateCooldownManager(settings.PLATE_COOLDOWN_SECONDS)
        self.listeners: List[Callable[[Dict[str, Any]], None]] = []

    def subscribe(self, callback: Callable[[Dict[str, Any]], None]):
        self.listeners.append(callback)

    def _emit(self, event_data: Dict[str, Any]):
        for cb in self.listeners:
            try:
                cb(event_data)
            except Exception:
                pass

    def process_detection(
        self,
        plate_number: str,
        direction: str,  # 'IN' or 'OUT'
        overview_img: Optional[str] = None,
        plate_img: Optional[str] = None,
        now: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        current_ts = now if now is not None else time.time()
        
        # Check cooldown
        is_cool, remaining = self.cooldown_mgr.is_on_cooldown(plate_number, current_ts)
        if is_cool:
            return None  # Suppress duplicate scan

        # Mark cooldown
        self.cooldown_mgr.record_capture(plate_number, current_ts)
        event_dt = datetime.fromtimestamp(current_ts)

        direction_upper = direction.upper()
        if direction_upper == "IN":
            session_info = db_service.record_entry(
                plate_number=plate_number,
                overview_img=overview_img,
                plate_img=plate_img,
                entry_time=event_dt
            )
        else:
            session_info = db_service.record_exit(
                plate_number=plate_number,
                overview_img=overview_img,
                plate_img=plate_img,
                exit_time=event_dt
            )

        # Broadcast event
        payload = {
            "event": "VEHICLE_LOGGED",
            "direction": direction_upper,
            "session": session_info,
            "active_count": db_service.count_active_in_yard(),
            "timestamp": event_dt.strftime("%Y-%m-%d %H:%M:%S")
        }
        self._emit(payload)
        return payload
