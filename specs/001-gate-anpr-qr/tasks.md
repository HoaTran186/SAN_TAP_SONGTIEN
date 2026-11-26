# Tasks: Hệ Thống Bắt Biển Số Xe Ra Vào & Ghi Nhận Giờ Vào/Ra Sân Tập

**Input**: Design documents from `specs/001-gate-anpr-qr/`  
**Prerequisites**: `spec.md`, `plan.md`

## Phase 1: Configuration & Database Foundation
- [x] T001 Implement `src/config.py` with camera RTSP links and storage paths
- [x] T002 Implement `src/database/models.py` (Vehicle, YardSession, YardEvent)
- [x] T003 Implement `src/database/db_service.py` with entry/exit pairing, duration calculator, and SQLite WAL mode

## Phase 2: Computer Vision & Anti-False-Positive Engine
- [x] T004 Implement `src/vision/plate_cooldown.py` (45s duplicate suppression window)
- [x] T005 Implement `src/vision/plate_detector.py` with Vehicle-First YOLOv8 check, camera watermark masking, and bumper ROI filtering
- [x] T006 Implement `src/vision/plate_ocr.py` with strict Vietnamese plate syntax, 1 vs 7 and 4 vs 7 disambiguation refiner, and whitelist matching
- [x] T007 Implement `src/tracker/yard_tracker.py` for matching vehicle entry with exit and calculating elapsed training yard duration

## Phase 3: Zero-Lag Dual RTSP Streaming & FastAPI Web Service
- [x] T008 Implement `src/vision/camera_stream.py` with zero-buffer FFmpeg TCP capture and pre-encoded JPEG caching
- [x] T009 Implement `src/web/app.py` with WebSocket real-time events, MJPEG video endpoints, and session management APIs
- [x] T010 Implement modern responsive Web Dashboard in `src/web/static/index.html` with:
  - Dual live camera feeds (Cổng Vào & Cổng Ra)
  - Live Yard Count badge (`🚗 Đang trong sân: N xe`)
  - Live Alert Banner when cars enter or exit
  - Historical Table with entry time, exit time, duration, and image modals

## Phase 4: Automated Testing & Verification
- [x] T011 Implement unit tests for cooldown, watermark rejection, plate disambiguation, and yard tracker
- [x] T012 Run test suite via `run_tests.py` and verify 100% passing
- [x] T013 Verify live server startup with `python main.py`
