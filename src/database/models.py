import sqlite3
import os
from typing import Optional

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plate_number TEXT NOT NULL UNIQUE,
    vehicle_type TEXT DEFAULT 'CAR',
    owner_info TEXT,
    is_active INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS yard_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_uuid TEXT NOT NULL UNIQUE,
    plate_number TEXT NOT NULL,
    normalized_plate TEXT NOT NULL,
    gate_in_time TIMESTAMP,
    in_time TIMESTAMP NOT NULL,
    timer_started_at TIMESTAMP,
    out_time TIMESTAMP,
    duration_seconds INTEGER,
    duration_str TEXT,
    in_overview_img TEXT,
    in_plate_img TEXT,
    out_overview_img TEXT,
    out_plate_img TEXT,
    camera_in_id TEXT DEFAULT 'CAM_IN',
    camera_out_id TEXT DEFAULT 'CAM_OUT',
    confidence REAL DEFAULT 0.0,
    status TEXT DEFAULT 'WAITING_CCCD', -- 'WAITING_CCCD', 'IN_YARD', 'COMPLETED'
    teacher_cccd TEXT,
    teacher_name TEXT,
    teacher_dob TEXT,
    teacher_gender TEXT,
    teacher_address TEXT,
    teacher_scanned_at TIMESTAMP,
    student_cccd TEXT,
    student_name TEXT,
    student_dob TEXT,
    student_gender TEXT,
    student_address TEXT,
    student_scanned_at TIMESTAMP,
    cccd_status TEXT DEFAULT 'PENDING', -- 'PENDING', 'TEACHER_DONE', 'COMPLETED'
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sessions_plate ON yard_sessions(normalized_plate);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON yard_sessions(status);
CREATE INDEX IF NOT EXISTS idx_sessions_in_time ON yard_sessions(in_time);

CREATE TABLE IF NOT EXISTS plate_corrections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    wrong_normalized TEXT NOT NULL UNIQUE,
    wrong_plate TEXT NOT NULL,
    correct_plate TEXT NOT NULL,
    hit_count INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_corrections_wrong ON plate_corrections(wrong_normalized);
"""

SAMPLE_VEHICLES = [
    ("63A-128.99", "Xe tập lái B2 Sông Tiền"),
    ("63A-254.37", "Xe tập lái B2 Sông Tiền"),
    ("63A-447.73", "Xe sát hạch Sông Tiền"),
    ("63A-315.37", "Xe tập lái B2 Sông Tiền"),
    ("63A-722.72", "Xe tải ISUZU Sông Tiền"),
    ("63A-321.47", "Xe tập lái Vios Sông Tiền"),
]

def init_database(db_path: str):
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        cursor = conn.cursor()

        # Migrate new columns for existing database
        for col_def in [
            "gate_in_time TIMESTAMP",
            "timer_started_at TIMESTAMP",
            "camera_in_id TEXT DEFAULT 'CAM_IN'",
            "camera_out_id TEXT DEFAULT 'CAM_OUT'",
            "confidence REAL DEFAULT 0.0",
            "teacher_cccd TEXT",
            "teacher_name TEXT",
            "teacher_dob TEXT",
            "teacher_gender TEXT",
            "teacher_address TEXT",
            "teacher_scanned_at TIMESTAMP",
            "student_cccd TEXT",
            "student_name TEXT",
            "student_dob TEXT",
            "student_gender TEXT",
            "student_address TEXT",
            "student_scanned_at TIMESTAMP",
            "cccd_status TEXT DEFAULT 'PENDING'",
        ]:
            try:
                cursor.execute(f"ALTER TABLE yard_sessions ADD COLUMN {col_def}")
            except sqlite3.OperationalError:
                pass

        # Populate initial whitelist if table is empty
        cursor.execute("SELECT COUNT(*) FROM vehicles")
        if cursor.fetchone()[0] == 0:
            for plate, owner in SAMPLE_VEHICLES:
                cursor.execute(
                    "INSERT OR IGNORE INTO vehicles (plate_number, owner_info) VALUES (?, ?)",
                    (plate, owner)
                )
        conn.commit()
    finally:
        conn.close()
