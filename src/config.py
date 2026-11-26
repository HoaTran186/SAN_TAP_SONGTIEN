import os
import warnings
from pathlib import Path
from pydantic import BaseModel

# Silence benign PyTorch CPU pin_memory warnings
warnings.filterwarnings("ignore", message=".*pin_memory.*")
warnings.filterwarnings("ignore", category=UserWarning, module="torch")

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
DATA_DIR = BASE_DIR / "data"
RECORDINGS_DIR = DATA_DIR / "recordings"

DATA_DIR.mkdir(parents=True, exist_ok=True)
MODELS_DIR.mkdir(parents=True, exist_ok=True)
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)

# Set Ultralytics config to project models directory
os.environ["YOLO_CONFIG_DIR"] = str(MODELS_DIR)

class Settings(BaseModel):
    APP_NAME: str = "Hệ Thống Bắt Biển Số Xe Ra Vào - Sông Tiền"
    PORT: int = 8000
    HOST: str = "0.0.0.0"

    # Database
    DB_PATH: str = str(DATA_DIR / "yard_system.db")
    RECORDINGS_DIR: str = str(RECORDINGS_DIR)

    # 2 Camera RTSP Feeds
    CAM_IN_SRC: str = "rtsp://admin:Vnpt123456@113.161.243.40:55233"      # Cổng Vào
    CAM_OUT_SRC: str = "rtsp://admin:Vnpt123456@113.161.243.40:55231"     # Cổng Ra

    # Cooldown in seconds (suppress duplicate scans while vehicle passes)
    PLATE_COOLDOWN_SECONDS: float = 45.0

    # Model settings
    MODELS_DIR: str = str(MODELS_DIR)
    YOLO_MODEL_PATH: str = "D:/AI/yolov8n.pt" if os.path.exists("D:/AI/yolov8n.pt") else str(BASE_DIR / "models" / "yolov8n.pt")

    # YOLOv11 2-Stage ANPR Models (Plate Detector & Character Recognizer)
    YOLO_PLATE_MODEL_PATH: str = str(BASE_DIR / "models" / "yolo11_plate.pt")
    YOLO_CHAR_MODEL_PATH: str = str(BASE_DIR / "models" / "yolo11_char.pt")

settings = Settings()
