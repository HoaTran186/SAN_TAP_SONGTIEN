import sqlite3
import re
import uuid
from typing import Optional, List, Dict, Any, Generator
from datetime import datetime
from contextlib import contextmanager
from src.config import settings
from src.database.models import Vehicle, YardSession

def normalize_plate(plate: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", plate).upper()

def format_duration(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} giây"
    minutes = seconds // 60
    secs = seconds % 60
    if minutes < 60:
        return f"{minutes} phút {secs}s" if secs > 0 else f"{minutes} phút"
    hours = minutes // 60
    rem_mins = minutes % 60
    return f"{hours} giờ {rem_mins} phút"

class DatabaseService:
    def __init__(self, db_path: str = settings.DB_PATH):
        self.db_path = db_path
        self._init_db()
        self._seed_registered_vehicles()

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
            
            # Registered Vehicles table
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS vehicles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plate_number TEXT UNIQUE NOT NULL,
                normalized_plate TEXT UNIQUE NOT NULL,
                brand TEXT DEFAULT 'Xe tập lái',
                vehicle_type TEXT DEFAULT 'Ô tô',
                is_active INTEGER DEFAULT 1
            );
            """)

            # Yard Sessions table (Tracks Entry, Exit, Duration)
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS yard_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_uuid TEXT UNIQUE NOT NULL,
                plate_number TEXT NOT NULL,
                normalized_plate TEXT NOT NULL,
                in_time TIMESTAMP NOT NULL,
                out_time TIMESTAMP,
                duration_seconds INTEGER,
                duration_str TEXT,
                in_overview_img TEXT,
                in_plate_img TEXT,
                out_overview_img TEXT,
                out_plate_img TEXT,
                status TEXT DEFAULT 'IN_YARD',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            """)
            conn.commit()

    def _seed_registered_vehicles(self):
        """Seed known center training cars."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            sample_cars = [
                ("63A-447.73", "VinFast VF e34 - Trắng"),
                ("63A-254.37", "Toyota Vios - Trắng"),
                ("63A-128.99", "Hyundai Accent - Trắng"),
            ]
            for plate, brand in sample_cars:
                norm = normalize_plate(plate)
                cursor.execute("""
                INSERT OR IGNORE INTO vehicles (plate_number, normalized_plate, brand)
                VALUES (?, ?, ?);
                """, (plate, norm, brand))
            conn.commit()

    def get_registered_plates(self) -> List[str]:
        with self.get_connection() as conn:
            rows = conn.execute("SELECT plate_number FROM vehicles WHERE is_active=1").fetchall()
            return [r["plate_number"] for r in rows]

    def record_entry(
        self,
        plate_number: str,
        overview_img: Optional[str] = None,
        plate_img: Optional[str] = None,
        entry_time: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Record a vehicle entering the training yard.
        """
        now = entry_time or datetime.now()
        norm = normalize_plate(plate_number)
        session_id = str(uuid.uuid4())

        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
            INSERT INTO yard_sessions (
                session_uuid, plate_number, normalized_plate, in_time,
                in_overview_img, in_plate_img, status
            ) VALUES (?, ?, ?, ?, ?, ?, 'IN_YARD')
            """, (session_id, plate_number, norm, now.strftime("%Y-%m-%d %H:%M:%S"), overview_img, plate_img))
            conn.commit()
            row_id = cursor.lastrowid

        return {
            "session_id": session_id,
            "db_id": row_id,
            "plate_number": plate_number,
            "event_type": "ENTRY",
            "in_time": now.strftime("%Y-%m-%d %H:%M:%S"),
            "status": "IN_YARD",
            "in_overview_img": overview_img,
            "in_plate_img": plate_img
        }

    def record_exit(
        self,
        plate_number: str,
        overview_img: Optional[str] = None,
        plate_img: Optional[str] = None,
        exit_time: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Record a vehicle exiting the training yard.
        Finds the most recent open session ('IN_YARD') for this plate and calculates duration.
        """
        now = exit_time or datetime.now()
        norm = normalize_plate(plate_number)

        with self.get_connection() as conn:
            cursor = conn.cursor()
            # Find open session
            row = conn.execute("""
            SELECT * FROM yard_sessions
            WHERE normalized_plate=? AND status='IN_YARD'
            ORDER BY id DESC LIMIT 1
            """, (norm,)).fetchone()

            if row:
                session_id = row["session_uuid"]
                in_time_dt = datetime.strptime(row["in_time"], "%Y-%m-%d %H:%M:%S")
                duration_sec = max(0, int((now - in_time_dt).total_seconds()))
                dur_str = format_duration(duration_sec)

                cursor.execute("""
                UPDATE yard_sessions
                SET out_time=?, duration_seconds=?, duration_str=?,
                    out_overview_img=?, out_plate_img=?, status='COMPLETED'
                WHERE session_uuid=?
                """, (
                    now.strftime("%Y-%m-%d %H:%M:%S"), duration_sec, dur_str,
                    overview_img, plate_img, session_id
                ))
                conn.commit()

                return {
                    "session_id": session_id,
                    "db_id": row["id"],
                    "plate_number": plate_number,
                    "event_type": "EXIT",
                    "in_time": row["in_time"],
                    "out_time": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "duration_seconds": duration_sec,
                    "duration_str": dur_str,
                    "status": "COMPLETED",
                    "in_overview_img": row["in_overview_img"],
                    "in_plate_img": row["in_plate_img"],
                    "out_overview_img": overview_img,
                    "out_plate_img": plate_img
                }
            else:
                # Car was already in yard before system started -> create exit-only record
                session_id = str(uuid.uuid4())
                cursor.execute("""
                INSERT INTO yard_sessions (
                    session_uuid, plate_number, normalized_plate, in_time, out_time,
                    duration_seconds, duration_str, out_overview_img, out_plate_img, status
                ) VALUES (?, ?, ?, ?, ?, 0, 'Chưa rõ giờ vào', ?, ?, 'COMPLETED')
                """, (
                    session_id, plate_number, norm, now.strftime("%Y-%m-%d %H:%M:%S"),
                    now.strftime("%Y-%m-%d %H:%M:%S"), overview_img, plate_img
                ))
                conn.commit()

                return {
                    "session_id": session_id,
                    "db_id": cursor.lastrowid,
                    "plate_number": plate_number,
                    "event_type": "EXIT",
                    "in_time": "Chưa rõ",
                    "out_time": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "duration_seconds": 0,
                    "duration_str": "Chưa rõ giờ vào",
                    "status": "COMPLETED",
                    "out_overview_img": overview_img,
                    "out_plate_img": plate_img
                }

    def count_active_in_yard(self) -> int:
        with self.get_connection() as conn:
            row = conn.execute("SELECT COUNT(*) as cnt FROM yard_sessions WHERE status='IN_YARD'").fetchone()
            return int(row["cnt"]) if row else 0

    def clear_all_sessions(self):
        """Clear all test yard session logs."""
        with self.get_connection() as conn:
            conn.execute("DELETE FROM yard_sessions")
            conn.commit()

    def list_sessions(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self.get_connection() as conn:
            rows = conn.execute("""
            SELECT * FROM yard_sessions ORDER BY id DESC LIMIT ?
            """, (limit,)).fetchall()
            return [dict(r) for r in rows]

db_service = DatabaseService()
