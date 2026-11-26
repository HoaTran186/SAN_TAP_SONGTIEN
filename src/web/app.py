import os
import cv2
import time
import asyncio
import json
import threading
from typing import Dict, List, Any, Optional
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.config import settings
from src.database.db_service import db_service
from src.database.models import Teacher, Student, Vehicle, GateSession
from src.vision.camera_stream import CameraStream
from src.vision.qr_scanner import QRScanner
from src.vision.plate_detector import PlateDetector
from src.vision.plate_ocr import PlateOCR
from src.vision.plate_cooldown import PlateCooldownManager
from src.gate.state_machine import GateStateMachine, GateState

app = FastAPI(title=settings.APP_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files directory
STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

RECORDINGS_DIR = Path(settings.RECORDINGS_DIR)
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/recordings", StaticFiles(directory=str(RECORDINGS_DIR)), name="recordings")

# Shared Vision & State Machine instances
cooldown_mgr = PlateCooldownManager(settings.PLATE_COOLDOWN_SECONDS)
gate_sm = GateStateMachine(cooldown_manager=cooldown_mgr, timeout_seconds=settings.SEQUENCE_TIMEOUT_SECONDS)
qr_scanner = QRScanner()
plate_detector = PlateDetector()
plate_ocr = PlateOCR()

# Cameras (720p preview width for fast, smooth, low-latency streaming)
cameras: Dict[str, CameraStream] = {
    "cam_in": CameraStream(source=settings.CAM_IN_SRC, name="Cổng Vào (Cam In)", preview_width=720),
    "cam_out": CameraStream(source=settings.CAM_OUT_SRC, name="Cổng Ra (Cam Out)", preview_width=720),
    "cam_qr": CameraStream(source=settings.CAM_QR_SRC, name="Quét QR (Cam QR)", preview_width=640),
}

# Active WebSocket connections
active_connections: List[WebSocket] = []
main_event_loop: Optional[asyncio.AbstractEventLoop] = None

async def broadcast_ws(payload: Dict[str, Any]):
    message = json.dumps(payload)
    disconnected = []
    for ws in active_connections:
        try:
            await ws.send_text(message)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        if ws in active_connections:
            active_connections.remove(ws)

def on_state_event(event_data: Dict[str, Any]):
    """Sync callback from state machine to broadcast via event loop."""
    global main_event_loop
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_ws(event_data), main_event_loop)

gate_sm.register_callback(on_state_event)

# Background AI Vision processing thread
vision_running = False
vision_thread: Optional[threading.Thread] = None

def vision_pipeline_worker():
    """
    Continuous background loop that monitors active camera feeds:
    1. CAM_QR: Checks for Teacher / Student QR codes (if not in ANPR_ONLY mode).
    2. CAM_IN & CAM_OUT: Continuously scans for vehicle license plates.
    """
    global vision_running
    last_qr_scan_time = 0.0
    last_plate_scan_time = 0.0

    while vision_running:
        now = time.time()
        
        # 1. QR Camera Scanner (runs every ~300ms if QR mode is enabled)
        if not settings.ANPR_ONLY_TEST_MODE and (now - last_qr_scan_time > 0.3):
            last_qr_scan_time = now
            qr_cam = cameras.get("cam_qr")
            if qr_cam:
                frame = qr_cam.read()
                if frame is not None:
                    results = qr_scanner.scan_frame(frame)
                    for r in results:
                        if r.role == "TEACHER" and gate_sm.state == GateState.IDLE:
                            gate_sm.process_teacher_qr(r.code)
                        elif r.role == "STUDENT" and gate_sm.state == GateState.WAITING_STUDENT:
                            gate_sm.process_student_qr(r.code)

        # 2. ANPR Camera Scanner (Scans both CAM_IN and CAM_OUT)
        should_scan_plate = settings.ANPR_ONLY_TEST_MODE or (gate_sm.state == GateState.WAITING_PLATE)
        if should_scan_plate and (now - last_plate_scan_time > 0.4):
            last_plate_scan_time = now
            
            # In ANPR Test Mode, scan both Cổng Vào and Cổng Ra
            cams_to_check = ["cam_in", "cam_out"] if settings.ANPR_ONLY_TEST_MODE else [
                "cam_in" if gate_sm.direction == "IN" else "cam_out"
            ]

            for active_cam_id in cams_to_check:
                anpr_cam = cameras.get(active_cam_id)
                if not anpr_cam:
                    continue
                frame = anpr_cam.read()
                if frame is None:
                    continue

                candidates = plate_detector.detect_plates_from_car(frame)
                for cand in candidates:
                    detected_plate = plate_ocr.read_plate(cand.cropped_plate)
                    if detected_plate:
                        # Save snapshot files
                        ts_str = time.strftime("%Y%m%d_%H%M%S")
                        clean_p = detected_plate.replace("-", "_").replace(".", "_")
                        overview_filename = f"car_{clean_p}_{ts_str}.jpg"
                        plate_filename = f"plate_{clean_p}_{ts_str}.jpg"
                        
                        overview_abs = os.path.join(settings.RECORDINGS_DIR, overview_filename)
                        plate_abs = os.path.join(settings.RECORDINGS_DIR, plate_filename)
                        
                        cv2.imwrite(overview_abs, frame)
                        cv2.imwrite(plate_abs, cand.cropped_plate)

                        # URL paths for web display
                        overview_web_url = f"/recordings/{overview_filename}"
                        plate_web_url = f"/recordings/{plate_filename}"

                        gate_sm.process_plate(
                            detected_plate,
                            cam_id=active_cam_id,
                            overview_path=overview_web_url,
                            plate_path=plate_web_url,
                            require_qr=not settings.ANPR_ONLY_TEST_MODE
                        )
                        break

        # Check session timeout
        gate_sm.check_timeout(now)
        time.sleep(0.04)

@app.on_event("startup")
def startup_event():
    global main_event_loop, vision_running, vision_thread
    main_event_loop = asyncio.get_event_loop()
    for cam in cameras.values():
        cam.start()

    vision_running = True
    vision_thread = threading.Thread(target=vision_pipeline_worker, daemon=True)
    vision_thread.start()

@app.on_event("shutdown")
def shutdown_event():
    global vision_running
    vision_running = False
    for cam in cameras.values():
        cam.stop()

@app.get("/", response_class=HTMLResponse)
def index_page():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return index_file.read_text(encoding="utf-8")
    return "<h1>Sông Tiền Gate System Dashboard</h1>"

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.append(websocket)
    current_status = gate_sm.get_status()
    await websocket.send_text(json.dumps({"event": "INIT_STATUS", **current_status}))
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in active_connections:
            active_connections.remove(websocket)

@app.get("/api/status")
def get_system_status():
    gate_sm.check_timeout()
    return {
        "gate": gate_sm.get_status(),
        "anpr_only_mode": settings.ANPR_ONLY_TEST_MODE,
        "cooldown_seconds": cooldown_mgr.cooldown_seconds,
        "cameras": {k: {"name": v.name, "source": v.source, "running": v.is_running} for k, v in cameras.items()}
    }

class ModeToggleReq(BaseModel):
    anpr_only: bool

@app.post("/api/mode/set")
def set_mode(req: ModeToggleReq):
    settings.ANPR_ONLY_TEST_MODE = req.anpr_only
    asyncio.run_coroutine_threadsafe(
        broadcast_ws({
            "event": "MODE_CHANGED",
            "anpr_only_mode": settings.ANPR_ONLY_TEST_MODE
        }),
        main_event_loop
    )
    return {"success": True, "anpr_only_mode": settings.ANPR_ONLY_TEST_MODE}

@app.get("/api/sessions")
def get_recent_sessions(limit: int = 20):
    return db_service.list_recent_sessions(limit=limit)

@app.get("/api/teachers")
def get_registered_teachers():
    with db_service.get_connection() as conn:
        rows = conn.execute("SELECT * FROM teachers WHERE is_active=1").fetchall()
        return [dict(r) for r in rows]

@app.get("/api/students")
def get_registered_students():
    with db_service.get_connection() as conn:
        rows = conn.execute("SELECT * FROM students WHERE is_active=1").fetchall()
        return [dict(r) for r in rows]

@app.get("/api/vehicles")
def get_registered_vehicles():
    with db_service.get_connection() as conn:
        rows = conn.execute("SELECT * FROM vehicles WHERE is_active=1").fetchall()
        return [dict(r) for r in rows]

class TeacherQRReq(BaseModel):
    code: str

class StudentQRReq(BaseModel):
    code: str

class PlateReq(BaseModel):
    plate: str
    cam_id: str = "cam_in"

@app.post("/api/scan/teacher")
def scan_teacher(req: TeacherQRReq):
    result = gate_sm.process_teacher_qr(req.code)
    return result

@app.post("/api/scan/student")
def scan_student(req: StudentQRReq):
    result = gate_sm.process_student_qr(req.code)
    return result

@app.post("/api/scan/plate")
def scan_plate(req: PlateReq):
    result = gate_sm.process_plate(req.plate, cam_id=req.cam_id)
    return result

def gen_frames(camera_id: str):
    cam = cameras.get(camera_id)
    if not cam:
        return
    last_sent_bytes = None
    while True:
        # Event-driven frame yielding: wake up instantly when a new frame is ready
        cam.frame_ready_event.wait(timeout=0.04)
        cam.frame_ready_event.clear()
        jpeg_bytes = cam.get_latest_jpeg()
        if jpeg_bytes is not None and jpeg_bytes is not last_sent_bytes:
            last_sent_bytes = jpeg_bytes
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n" + jpeg_bytes + b"\r\n")

@app.get("/video_feed/{camera_id}")
def video_feed(camera_id: str):
    if camera_id not in cameras:
        raise HTTPException(status_code=404, detail="Camera not found")
    return StreamingResponse(
        gen_frames(camera_id),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )
