from typing import Optional
from datetime import datetime
from pydantic import BaseModel, Field

class Vehicle(BaseModel):
    id: Optional[int] = None
    plate_number: str
    normalized_plate: str
    brand: str = "Xe tập lái"
    vehicle_type: str = "Ô tô"
    is_active: bool = True

class YardSession(BaseModel):
    id: Optional[int] = None
    session_uuid: str
    plate_number: str
    in_time: datetime
    out_time: Optional[datetime] = None
    duration_seconds: Optional[int] = None
    duration_str: Optional[str] = None
    in_overview_img: Optional[str] = None
    in_plate_img: Optional[str] = None
    out_overview_img: Optional[str] = None
    out_plate_img: Optional[str] = None
    status: str = "IN_YARD"  # 'IN_YARD' or 'COMPLETED'
    created_at: datetime = Field(default_factory=datetime.now)
