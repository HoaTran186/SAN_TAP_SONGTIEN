import os
import warnings

# Suppress benign PyTorch CPU pin_memory warnings and connection logs
warnings.filterwarnings("ignore", message=".*pin_memory.*")
warnings.filterwarnings("ignore", category=UserWarning, module="torch")
os.environ["PYTHONWARNINGS"] = "ignore"

import uvicorn
from src.config import settings

def main():
    print("=" * 70)
    print("  TRUNG TÂM ĐÀO TẠO LÁI XE SÔNG TIỀN - HỆ THỐNG ANPR 2 CAMERA")
    print("  Tự động bắt biển số xe ô tô & Ghi nhận Giờ Vào, Giờ Ra, Lưu Sân")
    print(f"  Camera Cổng Vào: {settings.CAM_IN_SRC}")
    print(f"  Camera Cổng Ra:  {settings.CAM_OUT_SRC}")
    print(f"  Web Dashboard:   http://localhost:{settings.PORT}")
    print("=" * 70)
    uvicorn.run("src.web.app:app", host=settings.HOST, port=settings.PORT, reload=False)

if __name__ == "__main__":
    main()

