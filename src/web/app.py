import os
import cv2
import time
import asyncio
import json
import threading
from typing import Dict, List, Any, Optional
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.config import settings
from src.database.db_service import db_service
from src.vision.camera_stream import CameraStream
from src.vision.plate_detector import PlateDetector
from src.vision.plate_ocr import PlateOCR
from src.vision.plate_cooldown import PlateCooldownManager
from src.tracker.yard_tracker import YardTracker
from src.vision.yolo11_anpr import YOLO11ANPR

app = FastAPI(title=settings.APP_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

RECORDINGS_DIR = Path(settings.RECORDINGS_DIR)
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/recordings", StaticFiles(directory=str(RECORDINGS_DIR)), name="recordings")

# Vision & Tracking components
cooldown_mgr = PlateCooldownManager(settings.PLATE_COOLDOWN_SECONDS)
yard_tracker = YardTracker(cooldown_manager=cooldown_mgr)
yolo11_anpr = YOLO11ANPR()
plate_detector = PlateDetector()
plate_ocr = PlateOCR()

# Dual 2K RTSP Cameras
cameras: Dict[str, CameraStream] = {
    "cam_in": CameraStream(source=settings.CAM_IN_SRC, name="Cổng Vào (Cam In)", preview_width=720),
    "cam_out": CameraStream(source=settings.CAM_OUT_SRC, name="Cổng Ra (Cam Out)", preview_width=720),
}

active_connections: List[WebSocket] = []
main_event_loop: Optional[asyncio.AbstractEventLoop] = None

async def broadcast_ws(payload: Dict[str, Any]):
    msg = json.dumps(payload)
    disconnected = []
    for ws in active_connections:
        try:
            await ws.send_text(msg)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        if ws in active_connections:
            active_connections.remove(ws)

def on_tracker_event(event_data: Dict[str, Any]):
    global main_event_loop
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_ws(event_data), main_event_loop)

yard_tracker.subscribe(on_tracker_event)

# Continuous background ANPR scanner for both cameras
vision_running = False
vision_thread: Optional[threading.Thread] = None

def anpr_monitor_worker():
    global vision_running
    last_scan_times = {"cam_in": 0.0, "cam_out": 0.0}

    while vision_running:
        now = time.time()
        for cam_id, direction in [("cam_in", "IN"), ("cam_out", "OUT")]:
            if now - last_scan_times[cam_id] > 0.4:  # Scan every 400ms
                last_scan_times[cam_id] = now
                cam = cameras.get(cam_id)
                if not cam:
                    continue
                frame = cam.read()
                if frame is None:
                    continue

                cam_name = "Cổng Vào" if direction == "IN" else "Cổng Ra"

                # Check if 2-stage YOLOv11 (Plate + Char) is available
                if yolo11_anpr.plate_model is not None and yolo11_anpr.char_model is not None:
                    candidates = yolo11_anpr.detect_plates(frame)
                    for cand in candidates:
                        detected_plate = yolo11_anpr.recognize_characters(cand.cropped_plate)
                        if detected_plate:
                            is_cool, _ = cooldown_mgr.is_on_cooldown(detected_plate, now)
                            if is_cool:
                                break

                            print(f"[YOLO11 ANPR] 🎯 {cam_name}: Bắt được biển số [{detected_plate}]")
                            ts_str = time.strftime("%Y%m%d_%H%M%S")
                            clean_p = detected_plate.replace("-", "_").replace(".", "_")
                            overview_name = f"car_{direction}_{clean_p}_{ts_str}.jpg"
                            plate_name = f"plate_{direction}_{clean_p}_{ts_str}.jpg"

                            overview_abs = os.path.join(settings.RECORDINGS_DIR, overview_name)
                            plate_abs = os.path.join(settings.RECORDINGS_DIR, plate_name)
                            cv2.imwrite(overview_abs, frame)
                            cv2.imwrite(plate_abs, cand.cropped_plate)

                            res = yard_tracker.process_detection(
                                plate_number=detected_plate,
                                direction=direction,
                                overview_img=f"/recordings/{overview_name}",
                                plate_img=f"/recordings/{plate_name}",
                                now=now
                            )
                            if res:
                                print(f"[YOLO11 ANPR] ✅ Đã lưu bản ghi {direction} cho [{detected_plate}]! Đang trong sân: {res.get('active_count', 0)} xe")
                            break
                    continue

                # Fallback: Vehicle-First + Bumper OCR
                candidates = plate_detector.detect_plates_from_frame(frame)
                if candidates:
                    for idx, cand in enumerate(candidates):
                        detected_plate = plate_ocr.read_plate(cand.cropped_plate)
                        if detected_plate:
                            is_cool, remaining = cooldown_mgr.is_on_cooldown(detected_plate, now)
                            if is_cool:
                                break

                            print(f"[ANPR] 🎯 {cam_name}: Phát hiện biển số [{detected_plate}]")
                            ts_str = time.strftime("%Y%m%d_%H%M%S")
                            clean_p = detected_plate.replace("-", "_").replace(".", "_")
                            overview_name = f"car_{direction}_{clean_p}_{ts_str}.jpg"
                            plate_name = f"plate_{direction}_{clean_p}_{ts_str}.jpg"

                            overview_abs = os.path.join(settings.RECORDINGS_DIR, overview_name)
                            plate_abs = os.path.join(settings.RECORDINGS_DIR, plate_name)
                            cv2.imwrite(overview_abs, frame)
                            cv2.imwrite(plate_abs, cand.cropped_plate)

                            res = yard_tracker.process_detection(
                                plate_number=detected_plate,
                                direction=direction,
                                overview_img=f"/recordings/{overview_name}",
                                plate_img=f"/recordings/{plate_name}",
                                now=now
                            )
                            if res:
                                print(f"[ANPR] ✅ Đã lưu bản ghi {direction} cho [{detected_plate}]! Đang trong sân: {res.get('active_count', 0)} xe")
                            break
        time.sleep(0.04)

@app.on_event("startup")
def startup():
    global main_event_loop, vision_running, vision_thread
    main_event_loop = asyncio.get_event_loop()

    # Silence benign Windows WSAECONNRESET / WinError 10054 when browser disconnects
    def custom_exception_handler(loop, context):
        exc = context.get("exception")
        if isinstance(exc, (ConnectionResetError, BrokenPipeError)) or (
            isinstance(exc, OSError) and getattr(exc, "winerror", None) == 10054
        ):
            return
        loop.default_exception_handler(context)

    main_event_loop.set_exception_handler(custom_exception_handler)

    for cam in cameras.values():
        cam.start()
    vision_running = True
    vision_thread = threading.Thread(target=anpr_monitor_worker, daemon=True)
    vision_thread.start()

@app.on_event("shutdown")
def shutdown():
    global vision_running
    vision_running = False
    for cam in cameras.values():
        cam.stop()

@app.get("/", response_class=HTMLResponse)
def index_page():
    index_file = STATIC_DIR / "index.html"
    if index_file.exists():
        return index_file.read_text(encoding="utf-8")
    return "<h1>Sông Tiền Yard Tracking System</h1>"

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.append(websocket)
    # Send initial status
    await websocket.send_text(json.dumps({
        "event": "INIT",
        "active_count": db_service.count_active_in_yard()
    }))
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        if websocket in active_connections:
            active_connections.remove(websocket)

@app.get("/api/status")
def get_status():
    return {
        "active_vehicles_in_yard": db_service.count_active_in_yard(),
        "cooldown_seconds": cooldown_mgr.cooldown_seconds,
        "cameras": {k: {"name": v.name, "source": v.source, "running": v.is_running} for k, v in cameras.items()}
    }

@app.get("/api/sessions")
def get_sessions(limit: int = 30):
    return db_service.list_sessions(limit=limit)

@app.post("/api/sessions/clear")
def clear_sessions():
    db_service.clear_all_sessions()
    cooldown_mgr.clear()
    asyncio.run_coroutine_threadsafe(
        broadcast_ws({"event": "DATA_CLEARED", "active_count": 0}),
        main_event_loop
    )
    return {"success": True, "message": "Đã xóa toàn bộ nhật ký xe và đặt lại cooldown!"}

class ManualScanReq(BaseModel):
    plate: str
    direction: str = "IN"

@app.post("/api/simulate/scan")
def simulate_scan(req: ManualScanReq):
    res = yard_tracker.process_detection(plate_number=req.plate, direction=req.direction)
    return {"success": True, "result": res}

async def gen_frames(camera_id: str, request: Request):
    cam = cameras.get(camera_id)
    if not cam:
        return
    last_sent_bytes = None
    while True:
        if await request.is_disconnected():
            break
        cam.frame_ready_event.wait(timeout=0.04)
        cam.frame_ready_event.clear()
        jpeg_bytes = cam.get_latest_jpeg()
        if jpeg_bytes is not None and jpeg_bytes is not last_sent_bytes:
            last_sent_bytes = jpeg_bytes
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n" + jpeg_bytes + b"\r\n")
        await asyncio.sleep(0.005)

@app.get("/video_feed/{camera_id}")
async def video_feed(camera_id: str, request: Request):
    if camera_id not in cameras:
        raise HTTPException(status_code=404, detail="Camera not found")
    return StreamingResponse(
        gen_frames(camera_id, request),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )
