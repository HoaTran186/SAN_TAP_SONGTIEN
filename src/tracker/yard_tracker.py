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
    - Manages cooldown per plate to prevent double counting
    - Emits real-time event to subscribers (WebSocket)
    """
    def __init__(self, cooldown_manager: Optional[PlateCooldownManager] = None, db: Optional[Any] = None):
        self.cooldown_mgr = cooldown_manager or PlateCooldownManager(settings.PLATE_COOLDOWN_SECONDS)
        self.db = db or db_service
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
        camera_id: Optional[str] = None,
        confidence: float = 0.0,
        now: Optional[float] = None,
        skip_cooldown_check: bool = False
    ) -> Optional[Dict[str, Any]]:
        current_ts = now if now is not None else time.time()

        if not skip_cooldown_check:
            # Check cooldown
            is_cool, remaining = self.cooldown_mgr.is_on_cooldown(plate_number, current_ts)
            if is_cool:
                return None  # Suppress duplicate scan within cooldown window
            # Record cooldown
            self.cooldown_mgr.record_capture(plate_number, current_ts)
        event_dt = datetime.fromtimestamp(current_ts)
        direction_upper = direction.upper()
        cam = camera_id or f"CAM_{direction_upper}"

        if direction_upper == "IN":
            # Kiểm tra logic VÀO: Xem xe đã có lượt vào đang hoạt động trong sân chưa
            active_sess = self.db.get_active_session_by_plate(plate_number) if hasattr(self.db, "get_active_session_by_plate") else None
            if active_sess:
                in_time_str = active_sess.get("in_time")
                try:
                    in_dt = datetime.strptime(in_time_str, "%Y-%m-%d %H:%M:%S")
                    diff_sec = (event_dt - in_dt).total_seconds()
                    # Nếu xe đã ghi nhận vào dưới 3 phút (180s), không tạo thêm lượt vào mới để tránh trùng lặp
                    if diff_sec < 180:
                        session_info = self.db.record_entry(
                            plate_number=plate_number,
                            overview_img=overview_img,
                            plate_img=plate_img,
                            entry_time=in_dt,
                            camera_id=cam,
                            confidence=confidence
                        )
                        payload = {
                            "event": "VEHICLE_LOGGED",
                            "direction": direction_upper,
                            "camera_id": cam,
                            "confidence": confidence,
                            "session": session_info,
                            "active_count": self.db.count_active_in_yard(),
                            "timestamp": event_dt.strftime("%Y-%m-%d %H:%M:%S")
                        }
                        self._emit(payload)
                        return payload
                except Exception:
                    pass

            session_info = self.db.record_entry(
                plate_number=plate_number,
                overview_img=overview_img,
                plate_img=plate_img,
                entry_time=event_dt,
                camera_id=cam,
                confidence=confidence
            )
        else:
            # Kiểm tra logic RA: Tự động ghép nối với lượt vào của xe trong sân (nếu có) để tính thời gian
            session_info = self.db.record_exit(
                plate_number=plate_number,
                overview_img=overview_img,
                plate_img=plate_img,
                exit_time=event_dt,
                camera_id=cam,
                confidence=confidence
            )

        payload = {
            "event": "VEHICLE_LOGGED",
            "direction": direction_upper,
            "camera_id": cam,
            "confidence": confidence,
            "session": session_info,
            "active_count": self.db.count_active_in_yard(),
            "timestamp": event_dt.strftime("%Y-%m-%d %H:%M:%S")
        }
        self._emit(payload)
        return payload
