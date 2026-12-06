# Implementation Plan: 5-Stage ANPR Pipeline (Sông Tiền)

## Các Giai Đoạn Triển Khai

1. **Giai đoạn 1: Thiết lập Cấu hình & Database SQLite WAL**
   - File: `src/config.py`, `src/database/models.py`, `src/database/db_service.py`
   - Bảng `yard_sessions`: lưu trữ phiên xe vào/ra, tính thời lượng, đường dẫn ảnh.
   - Bảng `vehicles`: lưu danh mục xe đăng ký của Sông Tiền để đối chiếu whitelist.

2. **Giai đoạn 2: Tầng 1 (YOLO Plate Detector) & Tầng 2 (OpenCV Deskew Preprocessor)**
   - File: `src/vision/plate_detector.py`
     - Tích hợp Ultralytics YOLO cho bài toán bắt biển số xe.
     - Lọc bỏ vùng watermark camera (`IPC` và timestamp).
   - File: `src/vision/plate_preprocessor.py`
     - Cắt ảnh biển số có viền an toàn.
     - Deskew căn góc thẳng ngang bằng `cv2.minAreaRect` / affine transform.
     - Tăng cường độ nét và tương phản với CLAHE.

3. **Giai đoạn 3: Tầng 3 (PaddleOCR Engine)**
   - File: `src/vision/ocr_engine.py`
     - Tích hợp PaddleOCR (PP-OCRv6 / PP-OCRv4) hoặc adapter tương thích.
     - Xử lý đọc biển 1 dòng và biển 2 dòng.

4. **Giai đoạn 4: Tầng 4 (Multi-frame Tracking & Voting)**
   - File: `src/tracker/plate_tracker_voting.py`
     - Gán `track_id` theo IOU cho cùng 1 xe khi di chuyển qua cổng.
     - Sliding window buffer đếm tần suất và chấm điểm tin cậy ký tự (Majority Voting).
     - Chốt kết quả biển số khi đạt độ ổn định.

5. **Giai đoạn 5: Tầng 5 (Hậu xử lý Quy tắc Biển số Việt Nam)**
   - File: `src/vision/vn_plate_rules.py`
     - Ma trận sửa lỗi ký tự theo cấu trúc: `[Tỉnh: 2 số][Seri: 1-2 chữ][Số: 4-5 số]`.
     - So khớp Whitelist Levenshtein distance.

6. **Giai đoạn 6: Quản lý Luồng Camera, Dịch vụ Lưu Sân & Web Dashboard**
   - File: `src/vision/camera_stream.py` (RTSP low-latency capture, pre-encoded JPEG).
   - File: `src/tracker/yard_tracker.py` (Ghi nhận giờ vào, giờ ra, tính giờ lưu sân).
   - File: `src/web/app.py` & `src/web/static/index.html` (FastAPI + WebSocket + Live dual camera preview + Nút xóa dữ liệu test).
   - File: `main.py` (Entry point).

7. **Giai đoạn 7: Kiểm thử Toàn Diện**
   - `run_tests.py` và các test case trong `tests/` kiểm tra từng tầng từ Preprocessor, OCR, Tracking/Voting, Post-processing đến Yard Tracker.
