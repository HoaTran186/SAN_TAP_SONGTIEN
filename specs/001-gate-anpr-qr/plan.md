# Implementation Plan: Driving Center 3-Camera Sequential Gate Authentication System

**Branch**: `001-gate-anpr-qr` | **Date**: 2026-11-26 | **Spec**: [spec.md](file:///d:/SAN_TAP_SONGTIEN/specs/001-gate-anpr-qr/spec.md)

**Input**: Feature specification from `specs/001-gate-anpr-qr/spec.md`

## Summary
Xây dựng hệ thống quản lý cổng trung tâm đào tạo lái xe Sông Tiền gồm 3 luồng camera chuyên biệt, thực thi quy trình xác thực tuần tự: **Mã QR Giáo Viên -> Mã QR Học Viên -> Biển Số Xe Tập Lái**. Hệ thống tích hợp bộ lọc hình học chống bắt nhầm decal dán kính/quảng cáo số điện thoại, module vi chỉnh phân biệt triệt để số `1` vs `7` và `4` vs `7`, cơ chế Cooldown 30s-60s cho biển số, và Web Dashboard thời gian thực.

## Technical Context

**Language/Version**: Python 3.10+  
**Primary Dependencies**: OpenCV (`opencv-python`), `easyocr` / `pytesseract`, `pyzbar` / OpenCV QRCodeDetector, `fastapi`, `uvicorn`, `websockets`, `pydantic`, `pytest`  
**Storage**: SQLite with WAL mode (`sqlite3`), storing Teachers, Students, Registered Vehicles, and Gate Sessions  
**Testing**: `pytest` covering OCR disambiguation, decal rejection, state machine sequences, and cooldown timing  
**Target Platform**: Windows 10/11 / Linux edge host connected to 3 IP/USB cameras  
**Project Type**: Multi-threaded Computer Vision Engine + Async Web Service + Real-time Dashboard  
**Performance Goals**: OCR & QR recognition < 300ms per frame, WebSocket latency < 150ms, frame throughput $\ge 20$ fps  
**Constraints**: Fully functional offline, strict sequential gate state transition, zero decal false positives, zero permanent plate lockouts (cooldown 30s-60s)  

## Constitution Check
- Strict Sequential Flow (GV -> HV -> Plate): Passed (Enforced by `GateStateMachine`)
- 3-Camera Specialized Topology: Passed (`cam_in`, `cam_out`, `cam_qr` isolated)
- Anti-False-Positive & Disambiguation: Passed (`GeometricFilter` + `DisambiguationRefiner`)
- Dynamic Plate Cooldown (30s - 60s): Passed (`PlateCooldownManager`)
- Spec-Driven Architecture & Testability: Passed (Full test suite with mock camera streams)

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
│   │   ├── qr_scanner.py
│   │   ├── plate_detector.py
│   │   ├── plate_ocr.py
│   │   └── plate_cooldown.py
│   ├── gate/
│   │   ├── __init__.py
│   │   └── state_machine.py
│   └── web/
│       ├── __init__.py
│       ├── app.py
│       └── static/
│           ├── index.html
│           ├── css/style.css
│           └── js/app.js
├── tests/
│   ├── __init__.py
│   ├── test_qr_scanner.py
│   ├── test_plate_disambiguation.py
│   ├── test_decal_rejection.py
│   ├── test_cooldown.py
│   └── test_state_machine.py
├── main.py
└── pyproject.toml / requirements.txt
```

## Implementation Phases

### Phase 1: Storage & Models
- Define SQLite schema for `teachers`, `students`, `vehicles`, and `gate_sessions`.
- Seed initial sample data for Trung tâm đào tạo lái xe Sông Tiền (Giáo viên, Học viên, Xe tập lái `63A-447.73`, `63A-254.37`).

### Phase 2: Computer Vision & Disambiguation Engine
- **QR Scanner**: Decode `GV-xxxx` (Teacher) and `HV-xxxx` (Student).
- **Plate Detector & Decal Filter**: Detect rectangular plate contours on vehicle bumper area; filter out windshield text, stickers, phone numbers.
- **Plate OCR & Disambiguation Refiner**:
  - Image preprocessing (bilateral filter, adaptive threshold, perspective warp).
  - OCR extraction.
  - Morphological disambiguation for `1` vs `7` and `4` vs `7`.
  - Whitelist correction.
- **Plate Cooldown Manager**: Thread-safe cache with TTL between 30s and 60s.

### Phase 3: Sequential State Machine
- Manage states: `IDLE` -> `WAITING_TEACHER_QR` -> `WAITING_STUDENT_QR` -> `WAITING_PLATE` -> `CONFIRMED`.
- Timeout handler (45s) and out-of-order rejection logic.
- Dispatch session confirmation events to database and WebSocket clients.

### Phase 4: Camera Pipeline & FastAPI Service
- Multi-threaded camera grabber supporting RTSP, Webcams, and virtual simulated feeds.
- FastAPI backend with WebSocket streaming, MJPEG live video feeds, and REST APIs.

### Phase 5: Real-time Web Dashboard & Audio Alerts
- Dark-mode responsive dashboard displaying 3 cameras (`CAM_IN`, `CAM_OUT`, `CAM_QR`).
- Visual 3-step progress bar with color-coded status badges.
- Session logs with vehicle plate photo and full vehicle snapshot.
