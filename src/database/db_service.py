import sqlite3
import re
from typing import Optional, List, Dict, Any, Generator
from datetime import datetime
from contextlib import contextmanager
from src.config import settings
from src.database.models import Teacher, Student, Vehicle, GateSession

def normalize_plate(plate: str) -> str:
    """Strip all punctuation and spaces for clean comparison."""
    return re.sub(r"[^A-Za-z0-9]", "", plate).upper()

class DatabaseService:
    def __init__(self, db_path: str = settings.DB_PATH):
        self.db_path = db_path
        self._init_db()
        self._seed_sample_data()

    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def _init_db(self):
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Teachers table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS teachers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                phone TEXT,
                department TEXT DEFAULT 'Đào tạo lái xe',
                is_active INTEGER DEFAULT 1
            );
            """)

            # Students table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                phone TEXT,
                course_name TEXT DEFAULT 'B2',
                is_active INTEGER DEFAULT 1
            );
            """)

            # Vehicles table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plate_number TEXT UNIQUE NOT NULL,
                normalized_plate TEXT UNIQUE NOT NULL,
                brand TEXT,
                vehicle_type TEXT DEFAULT 'Xe tập lái',
                is_active INTEGER DEFAULT 1
            );
            """)

            # Gate Sessions table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS gate_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_uuid TEXT UNIQUE NOT NULL,
                teacher_code TEXT NOT NULL,
                teacher_name TEXT NOT NULL,
                student_code TEXT NOT NULL,
                student_name TEXT NOT NULL,
                plate_number TEXT NOT NULL,
                direction TEXT NOT NULL,
                cam_id TEXT NOT NULL,
                overview_img_path TEXT,
                plate_img_path TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                status TEXT DEFAULT 'COMPLETED'
            );
            """)
            conn.commit()

    def _seed_sample_data(self):
        """Seed initial realistic data for Sông Tiền center."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # Seed Teachers
            teachers = [
                ("GV-01", "Thầy Nguyễn Văn Ngưỡng", "0913886076", "Đào tạo thực hành lái xe"),
                ("GV-02", "Thầy Trần Hoàng Nam", "0918123456", "Đào tạo thực hành lái xe"),
                ("GV-03", "Thầy Lê Minh Tuấn", "0909654321", "Đào tạo thực hành lái xe"),
            ]
            for code, name, phone, dept in teachers:
                cursor.execute("""
                INSERT OR IGNORE INTO teachers (code, full_name, phone, department)
                VALUES (?, ?, ?, ?);
                """, (code, name, phone, dept))

            # Seed Students
            students = [
                ("HV-101", "Học viên Trần Quốc Toản", "0987111222", "B2 - Khóa 42"),
                ("HV-102", "Học viên Lê Thị Thùy Trang", "0987333444", "B2 - Khóa 42"),
                ("HV-103", "Học viên Phạm Văn Đức", "0987555666", "C - Khóa 18"),
            ]
            for code, name, phone, course in students:
                cursor.execute("""
                INSERT OR IGNORE INTO students (code, full_name, phone, course_name)
                VALUES (?, ?, ?, ?);
                """, (code, name, phone, course))

            # Seed Vehicles (Including exact center plates from photos)
            vehicles = [
                ("63A-447.73", "VinFast VF e34 - Trắng", "Xe tập lái"),
                ("63A-254.37", "Toyota Vios - Trắng", "Xe tập lái"),
                ("63A-128.99", "Hyundai Accent - Trắng", "Xe tập lái"),
            ]
            for plate, brand, vtype in vehicles:
                norm = normalize_plate(plate)
                cursor.execute("""
                INSERT OR IGNORE INTO vehicles (plate_number, normalized_plate, brand, vehicle_type)
                VALUES (?, ?, ?, ?);
                """, (plate, norm, brand, vtype))

            conn.commit()

    def find_teacher_by_code(self, code: str) -> Optional[Teacher]:
        code = code.strip().upper()
        with self.get_connection() as conn:
            row = conn.execute("SELECT * FROM teachers WHERE UPPER(code)=? AND is_active=1", (code,)).fetchone()
            if row:
                return Teacher(**dict(row))
        return None

    def find_student_by_code(self, code: str) -> Optional[Student]:
        code = code.strip().upper()
        with self.get_connection() as conn:
            row = conn.execute("SELECT * FROM students WHERE UPPER(code)=? AND is_active=1", (code,)).fetchone()
            if row:
                return Student(**dict(row))
        return None

    def find_vehicle_by_plate(self, plate: str) -> Optional[Vehicle]:
        norm = normalize_plate(plate)
        with self.get_connection() as conn:
            row = conn.execute("SELECT * FROM vehicles WHERE normalized_plate=? AND is_active=1", (norm,)).fetchone()
            if row:
                return Vehicle(**dict(row))
        return None

    def get_registered_plates(self) -> List[str]:
        with self.get_connection() as conn:
            rows = conn.execute("SELECT plate_number FROM vehicles WHERE is_active=1").fetchall()
            return [r["plate_number"] for r in rows]

    def record_gate_session(self, session: GateSession) -> int:
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO gate_sessions (
                session_uuid, teacher_code, teacher_name, student_code, student_name,
                plate_number, direction, cam_id, overview_img_path, plate_img_path, created_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                session.session_uuid, session.teacher_code, session.teacher_name,
                session.student_code, session.student_name, session.plate_number,
                session.direction, session.cam_id, session.overview_img_path,
                session.plate_img_path, session.created_at.strftime("%Y-%m-%d %H:%M:%S"), session.status
            ))
            conn.commit()
            return cursor.lastrowid

    def list_recent_sessions(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            rows = conn.execute("""
            SELECT * FROM gate_sessions ORDER BY id DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(r) for r in rows]

db_service = DatabaseService()
