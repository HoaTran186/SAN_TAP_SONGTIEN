# Tasks: 5-Stage ANPR Pipeline (Sông Tiền)

- [ ] Task 1: Cấu hình `src/config.py` và Database `src/database/` (SQLite WAL mode)
- [ ] Task 2: Triển khai Tầng 1 (YOLO Plate Detector) `src/vision/plate_detector.py`
- [ ] Task 3: Triển khai Tầng 2 (OpenCV Deskew & Preprocessor) `src/vision/plate_preprocessor.py`
- [ ] Task 4: Triển khai Tầng 3 (PaddleOCR Engine) `src/vision/ocr_engine.py`
- [ ] Task 5: Triển khai Tầng 4 (Multi-frame Tracking & Voting) `src/tracker/plate_tracker_voting.py`
- [ ] Task 6: Triển khai Tầng 5 (Hậu xử lý Biển số VN & Whitelist) `src/vision/vn_plate_rules.py`
- [ ] Task 7: Triển khai Camera Stream `src/vision/camera_stream.py` & Cooldown Manager `src/vision/plate_cooldown.py`
- [ ] Task 8: Triển khai Yard Tracker `src/tracker/yard_tracker.py`
- [ ] Task 9: Triển khai FastAPI Server `src/web/app.py`, Web Dashboard `src/web/static/index.html` và `main.py`
- [ ] Task 10: Xây dựng bộ Unit Test tự động `tests/` và chạy `run_tests.py`
