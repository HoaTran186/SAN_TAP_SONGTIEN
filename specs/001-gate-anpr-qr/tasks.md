# Tasks: Driving Center 3-Camera Sequential Gate Authentication System

**Input**: Design documents from `specs/001-gate-anpr-qr/`  
**Prerequisites**: `spec.md`, `plan.md`

## Phase 1: Setup (Shared Infrastructure)
- [x] T001 Initialize repository layout (`src/`, `tests/`, `specs/`)
- [x] T002 Create `requirements.txt` with dependencies (`opencv-python`, `fastapi`, `uvicorn`, `pydantic`, `pytest`, `pillow`, etc.)
- [x] T003 Implement `src/config.py` for camera sources, cooldown intervals, and timeout settings

## Phase 2: Foundational (Database & Models)
- [x] T004 Implement `src/database/models.py` for Teacher, Student, Vehicle, and GateSession entities
- [x] T005 Implement `src/database/db_service.py` with SQLite WAL mode and seed data for Sông Tiền center
- [x] T006 Write tests for database operations in `tests/test_database.py`

## Phase 3: User Story 1 - Sequential Gate Verification (Priority: P1)
- [x] T007 Implement QR Code Scanner in `src/vision/qr_scanner.py` for `GV-xxxx` and `HV-xxxx`
- [x] T008 Implement Sequential Gate State Machine in `src/gate/state_machine.py` (GV -> HV -> Plate)
- [x] T009 Add out-of-order rejection and 45s session timeout logic in `src/gate/state_machine.py`
- [x] T010 Write unit tests for state transitions in `tests/test_state_machine.py`

## Phase 4: User Story 2 - Anti-Decal & False Positive Filtering (Priority: P1)
- [x] T011 Implement geometric plate bounding box filtering in `src/vision/plate_detector.py`
- [x] T012 Filter out non-bumper zones (windshield, rear glass, side stickers, Zalo phone numbers)
- [x] T013 Write unit test verifying decal rejection using artifact `media_1795420744213_c109faf7.jpg` in `tests/test_decal_rejection.py`

## Phase 5: User Story 3 - OCR Disambiguation Refiner (1 vs 7, 4 vs 7) (Priority: P1)
- [x] T014 Implement OCR character contour and aspect extraction in `src/vision/plate_ocr.py`
- [x] T015 Implement topological refinement:
  - Top horizontal bar detection to disambiguate `1` vs `7`
  - Crossbar & closed-triangle detection to disambiguate `4` vs `7`
- [x] T016 Implement center vehicle whitelist fuzzy matcher (Levenshtein distance $\le 1$)
- [x] T017 Write unit test verifying correct recognition on `63A-447.73` and `63A-254.37` in `tests/test_plate_disambiguation.py`

## Phase 6: User Story 4 - Dynamic Plate Cooldown (Priority: P2)
- [x] T018 Implement thread-safe `PlateCooldownManager` in `src/vision/plate_cooldown.py` with TTL 30s-60s
- [x] T019 Write unit tests verifying suppression within cooldown and re-acceptance after cooldown in `tests/test_cooldown.py`

## Phase 7: User Story 5 - Multi-camera Stream & Web Dashboard (Priority: P2)
- [x] T020 Implement `src/vision/camera_stream.py` supporting RTSP, USB webcams, and test video/image loop feeds
- [x] T021 Implement FastAPI app & WebSockets in `src/web/app.py`
- [x] T022 Create responsive Web Dashboard in `src/web/static/` showing:
  - 3 simultaneous camera feeds (`CAM_IN`, `CAM_OUT`, `CAM_QR`)
  - Real-time 3-step sequence status bar (GV -> HV -> Biển số)
  - Historical gate passage logs with plate and car snapshot modals
- [x] T023 Implement `main.py` entry point to start the full integrated system

## Phase 8: Verification & Demonstration
- [x] T024 Run entire test suite and achieve 100% pass rate (12/12 passing)
- [x] T025 Commit implementation to git branch `001-gate-anpr-qr`
