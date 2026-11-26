# Sông Tiền Driving Center - Gate Management System Constitution

## Core Principles

### I. Strict Sequential Authentication Flow (Non-Negotiable)
Every gate passage (Entry or Exit) must strictly follow the sequential multi-factor verification pipeline:
1. **Step 1 - Teacher Authentication**: Dedicated QR Camera reads and validates the Instructor QR code (`GV-xxxx`).
2. **Step 2 - Student Authentication**: Dedicated QR Camera reads and validates the Trainee QR code (`HV-xxxx`).
3. **Step 3 - Vehicle Plate Capture**: Inbound or Outbound ANPR camera captures and recognizes the vehicle license plate (`63A-xxx.xx`).
A session is only recorded and the barrier/gate trigger fired when all 3 factors match in exact sequence within an active session window (timeout: 45s).

### II. 3-Camera Specialized Topology
The system strictly operates across 3 independent camera channels:
- `CAM_IN` (Channel 1): Inbound ANPR camera monitoring entering lane.
- `CAM_OUT` (Channel 2): Outbound ANPR camera monitoring exiting lane.
- `CAM_QR` (Channel 3): Dedicated high-resolution QR scanner positioned at the driver window post.
No camera channel may cross responsibilities or pollute frame pipelines.

### III. Robust ANPR & Anti-False-Positive Standards
To prevent recurring detection errors:
1. **No Sticker/Decal False Positives**: Detections must satisfy strict plate geometry (rectangular 470x110mm or square 280x200mm aspect ratio), white background reflectance, dark border contour, and bounding-box location on vehicle bumper/trunk. Windshield text, stickers, and phone numbers (`Zalo: ...`) must be rejected.
2. **Character Disambiguation Engine**:
   - OCR character shapes must pass secondary geometric checks:
     - `1` vs `7`: Check presence and length of top horizontal bar and stroke angle.
     - `4` vs `7`: Check vertical vertical closed triangle / crossbar.
   - Multi-frame temporal voting: Only confirm plate reading when consistent across $\ge 3$ consecutive frames.
3. **Registered Vehicle Database Verification**: Captured plates must be matched and validated against the registered driving center vehicle database with Levenshtein fuzzy distance $\le 1$ to auto-correct OCR ambiguities.

### IV. Dynamic Plate Cooldown (30s - 60s)
A captured vehicle license plate is suppressed for re-triggering for a configurable cooldown window of 30 to 60 seconds (default 45s). After this window expires, the same plate can be scanned and processed again normally.

### V. Spec-Driven Architecture & Testability
All features, data schemas, state machines, and endpoints must be documented in Spec-Kit specifications before implementation. Every module must provide mock camera feeds and automated test suites for offline verification.

## Technology Stack & Constraints
- **Language & Runtime**: Python 3.10+, uv virtual environment.
- **Backend**: FastAPI with async WebSockets for real-time dashboard updates.
- **Computer Vision**: OpenCV (cv2), PyZbar / OpenCV QRCodeDetector, Ultralytics YOLOv8 for plate detection, EasyOCR with Vietnamese character normalization.
- **Database**: SQLite with WAL (Write-Ahead-Logging) mode for concurrency.
- **Frontend / UI**: Modern HTML5 / Tailwind CSS / Vanilla JS dashboard streaming live MJPEG/WebSockets for 3 cameras, sequence progress indicators, and session history.

## Governance
This Constitution establishes the foundational architectural rules for the Sông Tiền Driving Center gate automation system. All specs, plans, and code must adhere to these principles.

**Version**: 1.0.0 | **Ratified**: 2026-11-26 | **Last Amended**: 2026-11-26
