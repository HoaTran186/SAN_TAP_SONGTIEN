import time
import uuid
import threading
from typing import Optional, Dict, Any, Callable, List
from datetime import datetime
from src.config import settings
from src.database.models import Teacher, Student, Vehicle, GateSession
from src.database.db_service import db_service
from src.vision.plate_cooldown import PlateCooldownManager

class GateState:
    IDLE = "IDLE"                                   # Chờ quét mã Giáo Viên
    WAITING_STUDENT = "WAITING_STUDENT"             # Đã có GV, chờ quét mã Học Viên
    WAITING_PLATE = "WAITING_PLATE"                 # Đã có GV & HV, chờ đọc Biển Số Xe
    CONFIRMED = "CONFIRMED"                         # Hoàn tất quy trình, Mở cổng

class GateStateMachine:
    def __init__(
        self,
        cooldown_manager: Optional[PlateCooldownManager] = None,
        timeout_seconds: float = settings.SEQUENCE_TIMEOUT_SECONDS,
        direction: str = "IN"
    ):
        self.direction = direction.upper()
        self.timeout_seconds = timeout_seconds
        self.cooldown_mgr = cooldown_manager or PlateCooldownManager(settings.PLATE_COOLDOWN_SECONDS)
        
        self.state = GateState.IDLE
        self.session_id: Optional[str] = None
        self.current_teacher: Optional[Teacher] = None
        self.current_student: Optional[Student] = None
        self.current_vehicle: Optional[Vehicle] = None
        
        self.state_start_time: float = 0.0
        self.last_error_message: str = ""
        self._lock = threading.RLock()
        
        # Event callbacks: on_state_change, on_session_confirmed, on_error
        self.callbacks: List[Callable[[Dict[str, Any]], None]] = []

    def register_callback(self, cb: Callable[[Dict[str, Any]], None]):
        self.callbacks.append(cb)

    def _emit(self, event_type: str, data: Dict[str, Any]):
        payload = {
            "event": event_type,
            "direction": self.direction,
            "state": self.state,
            "timestamp": datetime.now().isoformat(),
            **data
        }
        for cb in self.callbacks:
            try:
                cb(payload)
            except Exception:
                pass

    def check_timeout(self, now: Optional[float] = None) -> bool:
        """Auto-resets if sequence is stuck for longer than timeout_seconds."""
        current = now if now is not None else time.time()
        with self._lock:
            if self.state in [GateState.WAITING_STUDENT, GateState.WAITING_PLATE]:
                if current - self.state_start_time > self.timeout_seconds:
                    self._reset_to_idle("Hết thời gian chờ phiên xác thực (Timeout).")
                    return True
        return False

    def _reset_to_idle(self, reason: str = ""):
        self.state = GateState.IDLE
        self.session_id = None
        self.current_teacher = None
        self.current_student = None
        self.current_vehicle = None
        self.state_start_time = 0.0
        self._emit("STATE_RESET", {"reason": reason})

    def process_teacher_qr(self, qr_code: str, now: Optional[float] = None) -> Dict[str, Any]:
        """
        Step 1: Process Teacher QR code.
        """
        current_ts = now if now is not None else time.time()
        with self._lock:
            self.check_timeout(current_ts)
            
            # Lookup teacher in DB
            teacher = db_service.find_teacher_by_code(qr_code)
            if not teacher:
                msg = f"Mã Giáo Viên '{qr_code}' không tồn tại hoặc đã bị khóa!"
                self.last_error_message = msg
                self._emit("ERROR", {"message": msg, "code": qr_code})
                return {"success": False, "message": msg, "state": self.state}

            # Start or restart session with new teacher
            self.session_id = str(uuid.uuid4())
            self.current_teacher = teacher
            self.current_student = None
            self.current_vehicle = None
            self.state = GateState.WAITING_STUDENT
            self.state_start_time = current_ts

            self._emit("TEACHER_SCANNED", {
                "session_id": self.session_id,
                "teacher": teacher.model_dump(),
                "next_step": "Quét mã Học Viên"
            })
            return {
                "success": True,
                "message": f"Đã xác nhận Giáo Viên: {teacher.full_name}",
                "state": self.state,
                "teacher": teacher.model_dump()
            }

    def process_student_qr(self, qr_code: str, now: Optional[float] = None) -> Dict[str, Any]:
        """
        Step 2: Process Student QR code.
        """
        current_ts = now if now is not None else time.time()
        with self._lock:
            self.check_timeout(current_ts)

            # Strict order check: Must be in WAITING_STUDENT
            if self.state != GateState.WAITING_STUDENT:
                msg = "Vui lòng quét mã QR Giáo Viên trước khi quét mã Học Viên!"
                self.last_error_message = msg
                self._emit("ERROR", {"message": msg, "code": qr_code})
                return {"success": False, "message": msg, "state": self.state}

            student = db_service.find_student_by_code(qr_code)
            if not student:
                msg = f"Mã Học Viên '{qr_code}' không tồn tại hoặc chưa kích hoạt!"
                self.last_error_message = msg
                self._emit("ERROR", {"message": msg, "code": qr_code})
                return {"success": False, "message": msg, "state": self.state}

            self.current_student = student
            self.state = GateState.WAITING_PLATE
            self.state_start_time = current_ts

            self._emit("STUDENT_SCANNED", {
                "session_id": self.session_id,
                "student": student.model_dump(),
                "next_step": "Chụp nhận diện biển số xe"
            })
            return {
                "success": True,
                "message": f"Đã xác nhận Học Viên: {student.full_name}",
                "state": self.state,
                "student": student.model_dump()
            }

    def process_plate(
        self,
        plate_str: str,
        cam_id: str = "cam_in",
        overview_path: Optional[str] = None,
        plate_path: Optional[str] = None,
        now: Optional[float] = None,
        require_qr: bool = True
    ) -> Dict[str, Any]:
        """
        Step 3: Process Vehicle Plate.
        If require_qr=False, allows direct testing of ANPR without prior QR scans.
        """
        current_ts = now if now is not None else time.time()
        with self._lock:
            self.check_timeout(current_ts)

            # Check cooldown first
            is_cool, remaining = self.cooldown_mgr.is_on_cooldown(plate_str, current_ts)
            if is_cool:
                msg = f"Biển số {plate_str} đang trong thời gian giãn cách ({remaining:.1f}s còn lại)"
                return {"success": False, "message": msg, "cooldown": True, "remaining": remaining}

            # If require_qr is True, must have scanned Teacher and Student first
            if require_qr and self.state != GateState.WAITING_PLATE:
                msg = "Chưa hoàn tất quét mã QR Giáo Viên và Học Viên theo thứ tự!"
                return {"success": False, "message": msg, "state": self.state}

            # Lookup vehicle in DB
            vehicle = db_service.find_vehicle_by_plate(plate_str)
            if not vehicle:
                vehicle = Vehicle(plate_number=plate_str, normalized_plate=plate_str, brand="Khác", vehicle_type="Ngoài danh sách")

            self.current_vehicle = vehicle
            self.state = GateState.CONFIRMED

            # Record cooldown timestamp
            self.cooldown_mgr.record_capture(plate_str, current_ts)

            direction_val = "IN" if "in" in cam_id.lower() else "OUT"
            t_code = self.current_teacher.code if self.current_teacher else "TEST_ANPR"
            t_name = self.current_teacher.full_name if self.current_teacher else "Chế độ Test ANPR"
            s_code = self.current_student.code if self.current_student else "TEST_ANPR"
            s_name = self.current_student.full_name if self.current_student else "Chế độ Test ANPR"

            # Save session to Database
            gate_session = GateSession(
                session_uuid=self.session_id or str(uuid.uuid4()),
                teacher_code=t_code,
                teacher_name=t_name,
                student_code=s_code,
                student_name=s_name,
                plate_number=plate_str,
                direction=direction_val,
                cam_id=cam_id,
                overview_img_path=overview_path,
                plate_img_path=plate_path,
                created_at=datetime.fromtimestamp(current_ts),
                status="COMPLETED"
            )
            session_db_id = db_service.record_gate_session(gate_session)

            result_payload = {
                "session_id": gate_session.session_uuid,
                "db_id": session_db_id,
                "teacher": {"code": t_code, "full_name": t_name},
                "student": {"code": s_code, "full_name": s_name},
                "vehicle": vehicle.model_dump(),
                "direction": direction_val,
                "plate_number": plate_str,
                "overview_path": overview_path,
                "plate_path": plate_path
            }

            self._emit("SESSION_CONFIRMED", result_payload)

            # Auto-reset state machine to IDLE after successful passage
            self.state = GateState.IDLE
            self.session_id = None
            self.current_teacher = None
            self.current_student = None
            self.current_vehicle = None

            return {
                "success": True,
                "message": f"Xác nhận qua cổng thành công cho xe {plate_str}!",
                "session": result_payload
            }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "state": self.state,
                "direction": self.direction,
                "session_id": self.session_id,
                "teacher": self.current_teacher.model_dump() if self.current_teacher else None,
                "student": self.current_student.model_dump() if self.current_student else None,
                "vehicle": self.current_vehicle.model_dump() if self.current_vehicle else None,
                "elapsed_in_state": time.time() - self.state_start_time if self.state_start_time > 0 else 0
            }
