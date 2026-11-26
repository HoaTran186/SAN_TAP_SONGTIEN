from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, Field

class Teacher(BaseModel):
    id: Optional[int] = None
    code: str  # e.g., 'GV-00123'
    full_name: str
    phone: Optional[str] = None
    department: str = "Đào tạo lái xe"
    is_active: bool = True

class Student(BaseModel):
    id: Optional[int] = None
    code: str  # e.g., 'HV-00567'
    full_name: str
    phone: Optional[str] = None
    course_name: str = "B2 - Khóa 42"
    is_active: bool = True

class Vehicle(BaseModel):
    id: Optional[int] = None
    plate_number: str  # e.g., '63A-447.73'
    normalized_plate: str  # e.g., '63A44773'
    brand: str = "VinFast / Toyota"
    vehicle_type: str = "Xe tập lái"
    is_active: bool = True

class GateSession(BaseModel):
    id: Optional[int] = None
    session_uuid: str
    teacher_code: str
    teacher_name: str
    student_code: str
    student_name: str
    plate_number: str
    direction: str  # 'IN' or 'OUT'
    cam_id: str     # 'cam_in' or 'cam_out'
    overview_img_path: Optional[str] = None
    plate_img_path: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.now)
    status: str = "COMPLETED"  # 'COMPLETED', 'REJECTED'
