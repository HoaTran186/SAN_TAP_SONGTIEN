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
    APP_NAME: str = "Hệ Thống Bắt Biển Số Xe Ra Vào - Sông Tiền (5-Stage ANPR)"
    PORT: int = 8000
    HOST: str = "0.0.0.0"
    # Địa chỉ công khai để tạo mã QR cho điện thoại quét (để trống = tự động lấy IP mạng LAN:PORT)
    # Ví dụ nếu dùng HTTPS/Ngrok: "https://abc123.ngrok-free.app"
    PUBLIC_BASE_URL: str = ""

    # Database & Storage
    DB_PATH: str = str(DATA_DIR / "yard_system.db")
    RECORDINGS_DIR: str = str(RECORDINGS_DIR)
    MODELS_DIR: str = str(MODELS_DIR)

    # 2 Camera RTSP Feeds (Luồng chính 2K cho AI đọc biển số)
    CAM_IN_SRC: str = "rtsp://admin:Vnpt123456@113.161.243.40:55231"      # Cổng Vào (Main 2K)
    CAM_OUT_SRC: str = "rtsp://admin:Vnpt123456@113.161.243.40:55233"     # Cổng Ra (Main 2K)

    # Luồng phụ (Sub-stream) nhẹ cho hiển thị trực tiếp trên Web (để trống sẽ tự động thử các đường dẫn phổ biến hoặc dùng luồng chính)
    # Ví dụ Dahua/KBVision/VNPT: rtsp://admin:Vnpt123456@113.161.243.40:55231/cam/realmonitor?channel=1&subtype=1
    # Ví dụ Hikvision:           rtsp://admin:Vnpt123456@113.161.243.40:55231/Streaming/Channels/102
    CAM_IN_SUB_SRC: str = ""
    CAM_OUT_SUB_SRC: str = ""

    # Cooldown & Tracking / Voting Parameters
    PLATE_COOLDOWN_SECONDS: float = 60.0
    TRACK_IOU_THRESHOLD: float = 0.25
    TRACK_MAX_AGE_FRAMES: int = 15
    VOTING_MIN_HITS: int = 1
    VOTING_WINDOW_SIZE: int = 10

    # Virtual Line Gate Control (Disabled by default: focuses 100% on plate recognition without line constraint)
    ENABLE_VIRTUAL_LINE: bool = False
    CAM_IN_LINE: tuple = ((0.05, 0.65), (0.95, 0.65))
    CAM_OUT_LINE: tuple = ((0.05, 0.60), (0.95, 0.60))

    # MySQL Configuration (Optional: switch from SQLite to MySQL server)
    USE_MYSQL: bool = False
    MYSQL_HOST: str = "localhost"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str = "root"
    MYSQL_PASSWORD: str = ""
    MYSQL_DB: str = "yard_system"

    # Model Paths
    YOLO_PLATE_MODEL_PATH: str = str(BASE_DIR / "models" / "yolo_plate.pt")
    YOLO_VEHICLE_MODEL_PATH: str = "D:/AI/yolov8n.pt" if os.path.exists("D:/AI/yolov8n.pt") else str(BASE_DIR / "models" / "yolov8n.pt")

settings = Settings()
