import sqlite3
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional
from src.config import settings
from src.database.models import init_database

def format_duration(seconds: Optional[int]) -> str:
    if seconds is None or seconds < 0:
        return "0 phút"
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    if hours > 0:
        return f"{hours} giờ {minutes} phút"
    return f"{max(1, minutes)} phút"

class DatabaseService:
    def __init__(self, db_path: str = settings.DB_PATH):
        self.db_path = db_path
        init_database(self.db_path)

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def normalize_plate(plate: str) -> str:
        return plate.replace("-", "").replace(".", "").replace(" ", "").upper()

    def get_registered_plates(self) -> List[str]:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT plate_number FROM vehicles WHERE is_active = 1")
            return [row["plate_number"] for row in cursor.fetchall()]
        finally:
            conn.close()

    def register_vehicle(self, plate_number: str, owner_info: str = "Xe tập lái Sông Tiền") -> bool:
        norm = self.normalize_plate(plate_number)
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO vehicles (plate_number, owner_info, is_active) VALUES (?, ?, 1)",
                (plate_number.strip().upper(), owner_info)
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def record_entry(
        self,
        plate_number: str,
        overview_img: Optional[str] = None,
        plate_img: Optional[str] = None,
        entry_time: Optional[datetime] = None,
        camera_id: str = "CAM_IN",
        confidence: float = 0.0
    ) -> Dict[str, Any]:
        """
        Ghi nhận xe vừa đi vào cổng:
        - Tạo phiên ở trạng thái 'WAITING_CCCD' (Chưa bắt đầu tính giờ).
        - Chỉ khi Giáo viên và Học viên quét xong đủ 2 CCCD thì mới chuyển sang 'IN_YARD' và bắt đầu tính giờ!
        """
        dt = entry_time or datetime.now()
        dt_str = dt.strftime("%Y-%m-%d %H:%M:%S")
        norm_plate = self.normalize_plate(plate_number)
        session_uuid = str(uuid.uuid4())

        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            # Nếu xe đang chờ quét CCCD hoặc đang tính giờ trong sân, không tạo trùng
            cursor.execute(
                "SELECT session_uuid FROM yard_sessions WHERE normalized_plate = ? AND status IN ('WAITING_CCCD', 'IN_YARD') ORDER BY in_time DESC LIMIT 1",
                (norm_plate,)
            )
            existing = cursor.fetchone()
            if existing:
                # Cập nhật bổ sung ảnh nếu trước đó chưa có
                cursor.execute(
                    """
                    UPDATE yard_sessions
                    SET in_overview_img = COALESCE(in_overview_img, ?),
                        in_plate_img = COALESCE(in_plate_img, ?)
                    WHERE session_uuid = ?
                    """,
                    (overview_img, plate_img, existing["session_uuid"])
                )
                conn.commit()
                return self.get_session(existing["session_uuid"])

            cursor.execute(
                """
                INSERT INTO yard_sessions (
                    session_uuid, plate_number, normalized_plate,
                    gate_in_time, in_time, timer_started_at,
                    in_overview_img, in_plate_img, camera_in_id, confidence,
                    status, cccd_status
                ) VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, 'WAITING_CCCD', 'PENDING')
                """,
                (session_uuid, plate_number, norm_plate, dt_str, dt_str, overview_img, plate_img, camera_id, confidence)
            )
            conn.commit()
            return self.get_session(session_uuid)
        finally:
            conn.close()

    def record_exit(
        self,
        plate_number: str,
        overview_img: Optional[str] = None,
        plate_img: Optional[str] = None,
        exit_time: Optional[datetime] = None,
        camera_id: str = "CAM_OUT",
        confidence: float = 0.0
    ) -> Dict[str, Any]:
        dt = exit_time or datetime.now()
        dt_str = dt.strftime("%Y-%m-%d %H:%M:%S")
        norm_plate = self.normalize_plate(plate_number)

        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            # 1. Tìm phiên đang tính giờ trong sân (IN_YARD) trước
            cursor.execute(
                "SELECT * FROM yard_sessions WHERE normalized_plate = ? AND status = 'IN_YARD' ORDER BY in_time DESC LIMIT 1",
                (norm_plate,)
            )
            row = cursor.fetchone()

            if row:
                row_dict = dict(row)
                session_uuid = row_dict["session_uuid"]
                start_time_str = row_dict.get("timer_started_at") or row_dict["in_time"]
                in_dt = datetime.strptime(start_time_str, "%Y-%m-%d %H:%M:%S")
                duration_sec = max(0, int((dt - in_dt).total_seconds()))
                duration_text = format_duration(duration_sec)

                cursor.execute(
                    """
                    UPDATE yard_sessions
                    SET out_time = ?, duration_seconds = ?, duration_str = ?,
                        out_overview_img = ?, out_plate_img = ?, camera_out_id = ?, status = 'COMPLETED'
                    WHERE session_uuid = ?
                    """,
                    (dt_str, duration_sec, duration_text, overview_img, plate_img, camera_id, session_uuid)
                )
                conn.commit()
                return self.get_session(session_uuid)

            # 2. Nếu xe ra khỏi sân nhưng trước đó vẫn ở trạng thái WAITING_CCCD (chưa quét đủ CCCD)
            cursor.execute(
                "SELECT * FROM yard_sessions WHERE normalized_plate = ? AND status = 'WAITING_CCCD' ORDER BY in_time DESC LIMIT 1",
                (norm_plate,)
            )
            waiting_row = cursor.fetchone()
            if waiting_row:
                session_uuid = waiting_row["session_uuid"]
                cursor.execute(
                    """
                    UPDATE yard_sessions
                    SET out_time = ?, duration_seconds = 0, duration_str = 'Chưa quét đủ CCCD',
                        out_overview_img = ?, out_plate_img = ?, camera_out_id = ?, status = 'COMPLETED'
                    WHERE session_uuid = ?
                    """,
                    (dt_str, overview_img, plate_img, camera_id, session_uuid)
                )
                conn.commit()
                return self.get_session(session_uuid)

            # 3. Xe ra mà chưa có bản ghi vào trước đó
            session_uuid = str(uuid.uuid4())
            cursor.execute(
                """
                INSERT INTO yard_sessions (
                    session_uuid, plate_number, normalized_plate,
                    gate_in_time, in_time, out_time, duration_seconds, duration_str,
                    out_overview_img, out_plate_img, camera_out_id, confidence, status
                ) VALUES (?, ?, ?, ?, ?, ?, 0, 'Không rõ giờ vào', ?, ?, ?, ?, 'COMPLETED')
                """,
                (session_uuid, plate_number, norm_plate, dt_str, dt_str, dt_str, overview_img, plate_img, camera_id, confidence)
            )
            conn.commit()
            return self.get_session(session_uuid)
        finally:
            conn.close()

    def get_session(self, session_uuid: str) -> Optional[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM yard_sessions WHERE session_uuid = ?", (session_uuid,))
            row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_active_session_by_plate(self, plate_number: str) -> Optional[Dict[str, Any]]:
        norm_plate = self.normalize_plate(plate_number)
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM yard_sessions WHERE normalized_plate = ? AND status IN ('WAITING_CCCD', 'IN_YARD') ORDER BY in_time DESC LIMIT 1",
                (norm_plate,)
            )
            row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_all_sessions(self, limit: int = 50) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM yard_sessions ORDER BY COALESCE(gate_in_time, in_time) DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def count_active_in_yard(self) -> int:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM yard_sessions WHERE status = 'IN_YARD'")
            return cursor.fetchone()[0]
        finally:
            conn.close()

    def count_waiting_cccd(self) -> int:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM yard_sessions WHERE status = 'WAITING_CCCD'")
            return cursor.fetchone()[0]
        finally:
            conn.close()

    def delete_session(self, session_uuid: str) -> Optional[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM yard_sessions WHERE session_uuid = ?", (session_uuid,))
            row = cursor.fetchone()
            if not row:
                return None
            session_data = dict(row)
            cursor.execute("DELETE FROM yard_sessions WHERE session_uuid = ?", (session_uuid,))
            conn.commit()
            return session_data
        finally:
            conn.close()

    def record_plate_correction(self, wrong_plate: str, correct_plate: str):
        """
        Ghi nhớ quy tắc sửa lỗi nhận diện (Self-Learning):
        - Lưu cặp (biển sai -> biển đúng) vào bảng plate_corrections.
        - Tự động đăng ký biển đúng vào bảng vehicles (whitelist) để lần sau hệ thống ưu tiên khớp.
        """
        wrong_clean = wrong_plate.strip().upper()
        correct_clean = correct_plate.strip().upper()
        wrong_norm = self.normalize_plate(wrong_clean)
        correct_norm = self.normalize_plate(correct_clean)

        if not wrong_norm or not correct_norm or wrong_norm == correct_norm:
            return

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO plate_corrections (wrong_normalized, wrong_plate, correct_plate, hit_count, created_at, updated_at)
                VALUES (?, ?, ?, 1, ?, ?)
                ON CONFLICT(wrong_normalized) DO UPDATE SET
                    correct_plate = excluded.correct_plate,
                    hit_count = hit_count + 1,
                    updated_at = excluded.updated_at
                """,
                (wrong_norm, wrong_clean, correct_clean, now_str, now_str)
            )
            # Tự động đưa biển đúng vào danh sách xe ưu tiên (Whitelist)
            cursor.execute(
                "INSERT OR IGNORE INTO vehicles (plate_number, owner_info, is_active) VALUES (?, ?, 1)",
                (correct_clean, "Tự động học từ sửa lỗi")
            )
            conn.commit()
        finally:
            conn.close()

    def get_plate_correction(self, plate_str: str) -> Optional[str]:
        """Tra cứu xem biển số OCR đọc ra đã từng bị người dùng sửa thành biển khác chưa."""
        norm = self.normalize_plate(plate_str)
        if not norm:
            return None
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT correct_plate FROM plate_corrections WHERE wrong_normalized = ?",
                (norm,)
            )
            row = cursor.fetchone()
            return row["correct_plate"] if row else None
        finally:
            conn.close()

    def get_all_corrections(self) -> List[Dict[str, Any]]:
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM plate_corrections ORDER BY updated_at DESC")
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def update_session(
        self,
        session_uuid: str,
        plate_number: Optional[str] = None,
        in_time: Optional[str] = None,
        out_time: Optional[str] = None,
        teacher_name: Optional[str] = None,
        teacher_cccd: Optional[str] = None,
        student_name: Optional[str] = None,
        student_cccd: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Cập nhật biển số, giờ vào/ra và thông tin CCCD giáo viên/học viên của một phiên xe.
        Nếu biển số thay đổi, tự động ghi nhớ vào bảng học máy (plate_corrections).
        """
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM yard_sessions WHERE session_uuid = ?", (session_uuid,))
            row = cursor.fetchone()
            if not row:
                return None

            old_plate = row["plate_number"]
            new_plate = plate_number.strip().upper() if plate_number and plate_number.strip() else old_plate
            new_norm = self.normalize_plate(new_plate)

            new_in_time = in_time.strip() if in_time and in_time.strip() else row["in_time"]
            # Nếu out_time được truyền là chuỗi rỗng "" -> xe chưa ra (IN_YARD)
            if out_time is not None:
                new_out_time = out_time.strip() if out_time.strip() else None
            else:
                new_out_time = row["out_time"]

            # Cập nhật thông tin GV / HV nếu có truyền vào
            row_dict = dict(row)
            new_t_name = teacher_name.strip() if teacher_name is not None else row_dict.get("teacher_name")
            new_t_cccd = teacher_cccd.strip() if teacher_cccd is not None else row_dict.get("teacher_cccd")
            new_s_name = student_name.strip() if student_name is not None else row_dict.get("student_name")
            new_s_cccd = student_cccd.strip() if student_cccd is not None else row_dict.get("student_cccd")
            if new_t_name == "":
                new_t_name = None
            if new_t_cccd == "":
                new_t_cccd = None
            if new_s_name == "":
                new_s_name = None
            if new_s_cccd == "":
                new_s_cccd = None

            if (new_t_cccd or new_t_name) and (new_s_cccd or new_s_name):
                new_cccd_status = "COMPLETED"
            elif (new_t_cccd or new_t_name):
                new_cccd_status = "TEACHER_DONE"
            else:
                new_cccd_status = "PENDING"

            # Tính toán lại thời lượng & trạng thái
            new_timer_started = row_dict.get("timer_started_at")
            if new_out_time:
                new_status = "COMPLETED"
                try:
                    in_dt = datetime.strptime(new_in_time, "%Y-%m-%d %H:%M:%S")
                    out_dt = datetime.strptime(new_out_time, "%Y-%m-%d %H:%M:%S")
                    duration_sec = max(0, int((out_dt - in_dt).total_seconds()))
                    duration_text = format_duration(duration_sec)
                except ValueError:
                    duration_sec = row["duration_seconds"] or 0
                    duration_text = row["duration_str"] or "0 phút"
            else:
                if new_cccd_status == "COMPLETED":
                    new_status = "IN_YARD"
                    if not new_timer_started:
                        new_timer_started = new_in_time
                elif row_dict.get("status") == "WAITING_CCCD":
                    new_status = "WAITING_CCCD"
                else:
                    new_status = "IN_YARD"
                duration_sec = None
                duration_text = None

            cursor.execute(
                """
                UPDATE yard_sessions
                SET plate_number = ?, normalized_plate = ?,
                    in_time = ?, timer_started_at = ?, out_time = ?,
                    duration_seconds = ?, duration_str = ?, status = ?,
                    teacher_name = ?, teacher_cccd = ?,
                    student_name = ?, student_cccd = ?,
                    cccd_status = ?
                WHERE session_uuid = ?
                """,
                (
                    new_plate, new_norm, new_in_time, new_timer_started, new_out_time,
                    duration_sec, duration_text, new_status,
                    new_t_name, new_t_cccd, new_s_name, new_s_cccd, new_cccd_status,
                    session_uuid
                )
            )
            conn.commit()
        finally:
            conn.close()

        # Tự động học nếu biển số bị sửa khác với biển OCR ban đầu
        learned = None
        if self.normalize_plate(old_plate) != new_norm:
            self.record_plate_correction(old_plate, new_plate)
            learned = f"{old_plate} -> {new_plate}"

        updated = self.get_session(session_uuid)
        if updated:
            updated["learned_correction"] = learned
        return updated

    def update_session_cccd(
        self,
        session_uuid: str,
        role: str,
        cccd: str,
        full_name: str,
        dob: str = "",
        gender: str = "",
        address: str = "",
        scan_time: Optional[datetime] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Ghi nhận thông tin quét CCCD BẮT BUỘC THEO THỨ TỰ:
        - Bước 1: Quét CCCD Giáo viên ('teacher') -> cccd_status = 'TEACHER_DONE', CHƯA tính giờ.
        - Bước 2: Quét CCCD Học viên ('student') -> cccd_status = 'COMPLETED', BẮT ĐẦU TÍNH GIỜ (status = 'IN_YARD', timer_started_at = NOW, in_time = NOW).
        """
        role_lower = (role or "").strip().lower()
        if role_lower not in ("teacher", "student"):
            raise ValueError("Vai trò phải là 'teacher' (Giáo viên) hoặc 'student' (Học viên).")

        cccd_clean = (cccd or "").strip()
        name_clean = (full_name or "").strip()
        if not cccd_clean or not name_clean:
            raise ValueError("Thiếu số CCCD hoặc Họ và Tên.")

        dt = scan_time or datetime.now()
        now_str = dt.strftime("%Y-%m-%d %H:%M:%S")
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM yard_sessions WHERE session_uuid = ?", (session_uuid,))
            row = cursor.fetchone()
            if not row:
                return None

            row_dict = dict(row)

            # Kiểm tra ràng buộc thứ tự bắt buộc & chống quét trùng CCCD
            if role_lower == "student":
                existing_teacher_cccd = (row_dict.get("teacher_cccd") or "").strip()
                if not existing_teacher_cccd:
                    raise ValueError("Bắt buộc phải quét CCCD Giáo viên trước khi quét CCCD Học viên!")
                if existing_teacher_cccd == cccd_clean:
                    raise ValueError("Số CCCD Học viên không được trùng với số CCCD Giáo viên đã quét!")
            elif role_lower == "teacher":
                existing_student_cccd = (row_dict.get("student_cccd") or "").strip()
                if existing_student_cccd and existing_student_cccd == cccd_clean:
                    raise ValueError("Số CCCD Giáo viên không được trùng với số CCCD Học viên đã quét!")

            if role_lower == "teacher":
                has_student = bool((row_dict.get("student_cccd") or "").strip())
                new_cccd_status = "COMPLETED" if has_student else "TEACHER_DONE"
                cursor.execute(
                    """
                    UPDATE yard_sessions
                    SET teacher_cccd = ?, teacher_name = ?, teacher_dob = ?,
                        teacher_gender = ?, teacher_address = ?, teacher_scanned_at = ?,
                        cccd_status = ?
                    WHERE session_uuid = ?
                    """,
                    (cccd_clean, name_clean, dob.strip(), gender.strip(), address.strip(), now_str, new_cccd_status, session_uuid)
                )
            else:
                # Bước 2 (Học viên) hoàn tất -> ĐÃ CÓ ĐẦY ĐỦ THÔNG TIN GV & HV -> BẮT ĐẦU TÍNH GIỜ PHIÊN!
                already_started = bool(row_dict.get("timer_started_at"))
                current_status = row_dict.get("status")
                new_timer_started = row_dict.get("timer_started_at") if already_started else now_str
                new_in_time = row_dict.get("in_time") if already_started else now_str
                new_status = "IN_YARD" if current_status == "WAITING_CCCD" else current_status

                cursor.execute(
                    """
                    UPDATE yard_sessions
                    SET student_cccd = ?, student_name = ?, student_dob = ?,
                        student_gender = ?, student_address = ?, student_scanned_at = ?,
                        cccd_status = 'COMPLETED',
                        timer_started_at = ?, in_time = ?, status = ?
                    WHERE session_uuid = ?
                    """,
                    (
                        cccd_clean, name_clean, dob.strip(), gender.strip(), address.strip(), now_str,
                        new_timer_started, new_in_time, new_status, session_uuid
                    )
                )

            conn.commit()
        finally:
            conn.close()

        return self.get_session(session_uuid)

    def clear_all_sessions(self):
        conn = self._get_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM yard_sessions")
            conn.commit()
        finally:
            conn.close()

db_service = DatabaseService()
