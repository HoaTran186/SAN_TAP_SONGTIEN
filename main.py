import uvicorn
from src.config import settings

def main():
    print("=" * 65)
    print("  TRUNG TÂM ĐÀO TẠO LÁI XE SÔNG TIỀN - HỆ THỐNG 3 CAMERA")
    print("  Quy trình tuần tự: Mã QR Giáo Viên ➔ Mã QR Học Viên ➔ Biển Số Xe")
    print(f"  Web Dashboard: http://localhost:{settings.PORT}")
    print("=" * 65)
    uvicorn.run("src.web.app:app", host=settings.HOST, port=settings.PORT, reload=False)

if __name__ == "__main__":
    main()
