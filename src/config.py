import os
from pathlib import Path
from pydantic import BaseModel

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
DATA_DIR = BASE_DIR / "data"
RECORDINGS_DIR = DATA_DIR / "recordings"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)

class Settings(BaseModel):
    # App
    APP_NAME: str = "Song Tien Driving Center Gate ANPR & QR System"
    PORT: int = 8000
    HOST: str = "0.0.0.0"
    
    # Database
    DB_PATH: str = str(DATA_DIR / "gate_system.db")
    
    # Camera Stream Config (can be RTSP URL, USB int index like 0, 1, 2, or test mp4 file)
    CAM_IN_SRC: str = "0"      # Camera Cổng Vào (ANPR)
    CAM_OUT_SRC: str = "1"     # Camera Cổng Ra (ANPR)
    CAM_QR_SRC: str = "2"      # Camera Quét QR Giáo Viên & Học Viên
    
    # Cooldown settings (Seconds: 30s to 60s)
    PLATE_COOLDOWN_SECONDS: float = 45.0
    
    # State Machine timeout (Seconds: if sequence not completed within this time, reset)
    SEQUENCE_TIMEOUT_SECONDS: float = 45.0
    
    # Model settings
    MODELS_DIR: str = str(MODELS_DIR)
    YOLO_MODEL_PATH: str = "D:/AI/yolov8n.pt" if os.path.exists("D:/AI/yolov8n.pt") else str(MODELS_DIR / "yolov8n.pt")

settings = Settings()
