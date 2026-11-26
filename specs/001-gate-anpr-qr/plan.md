# Implementation Plan: Hệ Thống Bắt Biển Số Xe Ra Vào & Ghi Nhận Giờ Vào/Ra Sân Tập

**Branch**: `001-gate-anpr-qr` | **Date**: 2026-11-26 | **Spec**: [spec.md](file:///d:/SAN_TAP_SONGTIEN/specs/001-gate-anpr-qr/spec.md)

## Summary
Triển khai hệ thống Computer Vision chuyên dụng xử lý 2 luồng Camera RTSP 2K thời gian thực tại Cổng Vào và Cổng Ra của Trung tâm đào tạo lái xe Sông Tiền. Hệ thống áp dụng nguyên tắc **Vehicle-First Detection** (chỉ tìm biển số khi có xe), bộ vi chỉnh ký tự dễ nhầm (`1/7`, `4/7`), cơ chế chống bắt trùng lặp Cooldown 45s, cơ sở dữ liệu SQLite theo dõi phiên xe vào - ra, và Web Dashboard mượt mà.

## Technical Context
- **Language**: Python 3.10+
- **Computer Vision**: OpenCV, Ultralytics YOLOv8n (`D:/AI/yolov8n.pt` cho nhận diện xe), EasyOCR (CPU 2 luồng) kết hợp Topological Disambiguation Refiner
- **Web Backend**: FastAPI, Uvicorn, WebSockets
- **Storage**: SQLite WAL mode (`data/yard_system.db`)
- **Camera Feeds**:
  - `CAM_IN`: `rtsp://admin:Vnpt123456@113.161.243.40:55233`
  - `CAM_OUT`: `rtsp://admin:Vnpt123456@113.161.243.40:55231`

## Project Structure
```text
D:\SAN_TAP_SONGTIEN\
├── .specify/
├── specs/001-gate-anpr-qr/
│   ├── spec.md
│   ├── plan.md
│   └── tasks.md
├── src/
│   ├── __init__.py
│   ├── config.py
│   ├── database/
│   │   ├── __init__.py
│   │   ├── models.py
│   │   └── db_service.py
│   ├── vision/
│   │   ├── __init__.py
│   │   ├── camera_stream.py
│   │   ├── plate_detector.py
│   │   ├── plate_ocr.py
│   │   └── plate_cooldown.py
│   ├── tracker/
│   │   ├── __init__.py
│   │   └── yard_tracker.py
│   └── web/
│       ├── __init__.py
│       ├── app.py
│       └── static/
│           └── index.html
├── tests/
│   ├── __init__.py
│   ├── test_cooldown.py
│   ├── test_decal_and_watermark.py
│   ├── test_plate_disambiguation.py
│   └── test_yard_tracker.py
├── main.py
└── run_tests.py
```
