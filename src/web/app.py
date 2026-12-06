import os
import cv2
import time
import base64
import asyncio
import json
import threading
from datetime import datetime
from typing import Dict, List, Any, Optional
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from src.config import settings
from src.database.db_service import db_service
from src.utils.cccd_parser import get_lan_ip, parse_vietnam_cccd_qr, decode_qr_from_image_bytes
from src.vision.camera_stream import CameraStream
from src.vision.plate_detector import YOLOPlateDetector
from src.vision.plate_preprocessor import PlatePreprocessor
from src.vision.ocr_engine import PaddleOCREngine
from src.vision.vn_plate_rules import vn_plate_rules
from src.vision.plate_cooldown import PlateCooldownManager
from src.tracker.plate_tracker_voting import MultiFramePlateTrackerVoting
from src.tracker.yard_tracker import YardTracker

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

# Core ANPR 5-Stage Components
cooldown_mgr = PlateCooldownManager(settings.PLATE_COOLDOWN_SECONDS)
yard_tracker = YardTracker(cooldown_manager=cooldown_mgr)

plate_detector = YOLOPlateDetector()
preprocessor = PlatePreprocessor()
ocr_engine = PaddleOCREngine()

from src.tracker.virtual_line import VirtualLine

# Virtual Lines per camera gate
virtual_lines: Dict[str, VirtualLine] = {
    "cam_in": VirtualLine(
        name="VẠCH ĐIỀU KHIỂN CỔNG VÀO",
        p1=settings.CAM_IN_LINE[0],
        p2=settings.CAM_IN_LINE[1]
    ),
    "cam_out": VirtualLine(
        name="VẠCH ĐIỀU KHIỂN CỔNG RA",
        p1=settings.CAM_OUT_LINE[0],
        p2=settings.CAM_OUT_LINE[1]
    ),
}

# Dedicated Multi-frame Trackers with Voting per camera (Line crossing optional)
trackers: Dict[str, MultiFramePlateTrackerVoting] = {
    "cam_in": MultiFramePlateTrackerVoting(virtual_line=virtual_lines["cam_in"] if settings.ENABLE_VIRTUAL_LINE else None),
    "cam_out": MultiFramePlateTrackerVoting(virtual_line=virtual_lines["cam_out"] if settings.ENABLE_VIRTUAL_LINE else None),
}

# Dual 2K RTSP Cameras (Hỗ trợ tách riêng Sub-stream nhẹ cho hiển thị web, Main 2K cho AI)
cameras: Dict[str, CameraStream] = {
    "cam_in": CameraStream(
        source=settings.CAM_IN_SRC,
        sub_source=settings.CAM_IN_SUB_SRC,
        name="Cổng Vào (Cam In)",
        preview_width=800
    ),
    "cam_out": CameraStream(
        source=settings.CAM_OUT_SRC,
        sub_source=settings.CAM_OUT_SUB_SRC,
        name="Cổng Ra (Cam Out)",
        preview_width=800
    ),
}

# Hook live virtual line overlay onto camera streams ONLY IF ENABLED
if settings.ENABLE_VIRTUAL_LINE:
    cameras["cam_in"].set_overlay_fn(lambda f: virtual_lines["cam_in"].draw(f, time.time()))
    cameras["cam_out"].set_overlay_fn(lambda f: virtual_lines["cam_out"].draw(f, time.time()))
else:
    cameras["cam_in"].set_overlay_fn(None)
    cameras["cam_out"].set_overlay_fn(None)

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

def get_public_base_url() -> str:
    if settings.PUBLIC_BASE_URL and settings.PUBLIC_BASE_URL.strip():
        return settings.PUBLIC_BASE_URL.strip().rstrip("/")
    return f"http://{get_lan_ip()}:{settings.PORT}"


def on_tracker_event(event_data: Dict[str, Any]):
    global main_event_loop
    sess = event_data.get("session")
    if isinstance(sess, dict) and sess.get("session_uuid"):
        event_data["qr_url"] = f"{get_public_base_url()}/scan/{sess['session_uuid']}"
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_ws(event_data), main_event_loop)

yard_tracker.subscribe(on_tracker_event)

# Continuous 5-Stage ANPR Background Workers (1 luồng riêng cho mỗi camera)
vision_running = False
vision_threads: List[threading.Thread] = []
ocr_lock = threading.Lock()

def anpr_camera_worker(cam_id: str, direction: str):
    """
    Luồng ANPR độc lập cho từng camera (Cổng Vào / Cổng Ra):
    - Quét nhanh nhịp 80ms (~12.5 FPS)
    - Bỏ qua OCR khi biển số còn quá nhỏ (< 65x18 px) để tránh lãng phí GPU/CPU
    - Khóa chéo camera đối diện ngay khi chốt biển hợp lệ
    """
    global vision_running
    cam_name = "Cổng Vào" if direction == "IN" else "Cổng Ra"
    last_processed_frame_time = 0.0

    while vision_running:
        t0 = time.time()
        cam = cameras.get(cam_id)
        tracker = trackers.get(cam_id)
        if not cam or not tracker:
            time.sleep(0.1)
            continue

        # Chỉ chạy AI khi camera có khung hình mới thực sự (tránh chạy lặp trên cùng 1 frame)
        if cam.last_frame_time == last_processed_frame_time:
            time.sleep(0.02)
            continue

        frame = cam.read()
        if frame is None:
            time.sleep(0.05)
            continue
        last_processed_frame_time = cam.last_frame_time

        now = time.time()

        # -----------------------------------------------------------------
        # BƯỚC 1: YOLO Detection (FP16 GPU cực nhanh, KHÔNG chạy OCR ở đây)
        # -----------------------------------------------------------------
        pboxes = plate_detector.detect(frame)
        boxes_with_conf = [(pb.bbox, pb.confidence) for pb in pboxes]

        # -----------------------------------------------------------------
        # BƯỚC 2: Tracking (Theo dõi vệt di chuyển qua các frame, lưu best crop)
        # -----------------------------------------------------------------
        ready_tracks = tracker.update_pipeline(
            boxes=boxes_with_conf,
            frame=frame,
            default_direction=direction,
            now=now
        )

        # Duyệt qua các track xe sẵn sàng nhận diện
        for track in ready_tracks:
            # Dùng đúng khung hình & tọa độ khớp nhau để không bị cắt lệch khi xe đang di chuyển nhanh
            if track.frames_since_seen == 0:
                ocr_frame = frame
                ocr_bbox = track.bbox
            else:
                ocr_frame = track.best_frame if track.best_frame is not None else frame
                ocr_bbox = track.best_bbox

            # Chỉ bỏ qua khi biển quá nhỏ (< 35x12 px)
            _, _, bw, bh = ocr_bbox
            if bw < 35 or bh < 12:
                continue

            # ---------------------------------------------------------
            # BƯỚC 4: OCR trên đúng vùng biển số của khung hình khớp tọa độ
            # ---------------------------------------------------------
            enhanced_crop, gray_crop = preprocessor.preprocess(ocr_frame, ocr_bbox)

            with ocr_lock:
                ocr_results = ocr_engine.read_text(enhanced_crop)
            valid_ocr = [r for r in ocr_results if r.confidence >= 0.20]
            tokens = [r.text for r in valid_ocr]

            plate_str = vn_plate_rules.process(tokens)
            plate_conf = max([r.confidence for r in valid_ocr], default=0.0) if valid_ocr else 0.0

            # Fallback sang gray_crop nếu ảnh màu tăng cường chưa đọc được
            if not plate_str and gray_crop is not None and gray_crop.size > 0:
                with ocr_lock:
                    gray_ocr_results = ocr_engine.read_text(gray_crop)
                valid_gray = [r for r in gray_ocr_results if r.confidence >= 0.20]
                tokens_gray = [r.text for r in valid_gray]
                plate_str_gray = vn_plate_rules.process(tokens_gray)
                if plate_str_gray:
                    plate_str = plate_str_gray
                    plate_conf = max([r.confidence for r in valid_gray], default=0.0) if valid_gray else 0.0
                    valid_ocr = valid_gray

            # KIỂM TRA ĐỊNH DẠNG: Chỉ khi ĐÚNG CHUẨN ĐỊNH DẠNG BIỂN SỐ Ô TÔ VIỆT NAM mới tiến hành chụp & lưu!
            if not plate_str or not vn_plate_rules.is_valid_vietnamese_car_plate(plate_str):
                # Biển số chưa đọc đủ ký tự hoặc chưa đúng định dạng chuẩn ô tô VN, tiếp tục theo dõi track
                continue

            # Đọc đúng định dạng chuẩn ô tô Việt Nam!
            track.ocr_done = True
            # Hướng cố định theo camera: camera nào bắt được đầu tiên thì bên đó quyết định VÀO hay RA
            detected_direction = direction
            print(f"[ANPR Pipeline] 🎯 Camera [{cam_name}]: Nhận diện biển số ô tô hợp lệ -> [{plate_str}] (conf: {plate_conf:.2f})")

            # ---------------------------------------------------------
            # BƯỚC 5: KIỂM TRA LOGIC VÀO / RA & KHÓA CHÉO (Cross-Camera Lock)
            # Nếu một camera đã bắt biển này (VÀO hoặc RA), camera kia KHÔNG CẦN bắt lại!
            # ---------------------------------------------------------
            is_cool, remaining = cooldown_mgr.is_on_cooldown(plate_str, now)
            if is_cool:
                print(f"[Logic VÀO/RA] ⏳ Biển số [{plate_str}] vừa được xử lý trên hệ thống (còn {remaining:.1f}s cooldown) -> {cam_name} bỏ qua, không bắt lại")
                track.committed = True
                continue

            # Nếu là Cổng Vào (IN): Kiểm tra xem xe đã có lượt vào đang ở trong sân chưa
            if detected_direction == "IN":
                active_sess = db_service.get_active_session_by_plate(plate_str)
                if active_sess:
                    in_time_str = active_sess.get("in_time")
                    try:
                        in_dt = datetime.strptime(in_time_str, "%Y-%m-%d %H:%M:%S")
                        diff_sec = now - in_dt.timestamp()
                        if diff_sec < 180:
                            print(f"[Logic VÀO/RA] ℹ️ Xe [{plate_str}] đã vào sân cách đây {int(diff_sec)}s -> Giữ nguyên phiên hiện tại, không tạo trùng")
                            track.committed = True
                            continue
                    except Exception:
                        pass

            # Nếu là Cổng Ra (OUT): Kiểm tra khớp phiên xe trong sân
            if detected_direction == "OUT":
                active_sess = db_service.get_active_session_by_plate(plate_str)
                if active_sess:
                    print(f"[Logic VÀO/RA] ✅ Khớp phiên xe [{plate_str}] vào lúc {active_sess.get('in_time')} -> Chuyển sang ĐÃ RỜI SÂN")
                else:
                    print(f"[Logic VÀO/RA] ℹ️ Xe [{plate_str}] rời sân (chưa có bản ghi lúc vào trước đó)")

            # ---------------------------------------------------------
            # BƯỚC 6: GHI DATABASE & LƯU ẢNH & KHÓA CHÉO CAMERA KIA
            # ---------------------------------------------------------
            # Kích hoạt Cooldown dùng chung cho cả 2 camera
            cooldown_mgr.record_capture(plate_str, now)
            track.committed = True

            # Khóa / hủy ngay các track liên quan đến biển số này ở camera đối diện
            other_cam_id = "cam_out" if cam_id == "cam_in" else "cam_in"
            if other_cam_id in trackers:
                trackers[other_cam_id].suppress_plate(plate_str)

            ts_str = time.strftime("%Y%m%d_%H%M%S")
            clean_p = plate_str.replace("-", "_").replace(".", "_")
            overview_name = f"car_{detected_direction}_{clean_p}_{ts_str}.jpg"
            plate_name = f"plate_{detected_direction}_{clean_p}_{ts_str}.jpg"

            overview_abs = os.path.join(settings.RECORDINGS_DIR, overview_name)
            plate_abs = os.path.join(settings.RECORDINGS_DIR, plate_name)

            full_save_frame = track.best_frame if track.best_frame is not None else frame
            save_crop = enhanced_crop if enhanced_crop is not None and enhanced_crop.size > 0 else (track.best_crop if track.best_crop is not None else frame)

            # Lưu ảnh nén JPEG 82 để ghi đĩa cực nhanh (~10ms) và hiển thị tức thì lên web
            cv2.imwrite(overview_abs, full_save_frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
            cv2.imwrite(plate_abs, save_crop, [cv2.IMWRITE_JPEG_QUALITY, 88])

            res = yard_tracker.process_detection(
                plate_number=plate_str,
                direction=detected_direction,
                overview_img=f"/recordings/{overview_name}",
                plate_img=f"/recordings/{plate_name}",
                camera_id=cam_name,
                confidence=plate_conf,
                now=now,
                skip_cooldown_check=True
            )
            if res:
                print(f"[ANPR Pipeline] ✅ [DATABASE] Đã lưu {detected_direction} cho [{plate_str}]! Số xe trong sân: {res.get('active_count', 0)}")

        elapsed = time.time() - t0
        # Tự động tăng tốc (50ms) khi đang có xe trước cổng, giảm tải (120ms) khi cổng trống để video web siêu mượt
        dynamic_interval = 0.05 if (pboxes or tracker.tracks) else 0.12
        if elapsed < dynamic_interval:
            time.sleep(dynamic_interval - elapsed)

@app.on_event("startup")
def startup():
    global main_event_loop, vision_running, vision_threads
    main_event_loop = asyncio.get_event_loop()

    # Suppress benign Windows WinError 10054 on disconnect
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
    vision_threads = [
        threading.Thread(target=anpr_camera_worker, args=("cam_in", "IN"), daemon=True),
        threading.Thread(target=anpr_camera_worker, args=("cam_out", "OUT"), daemon=True),
    ]
    for t in vision_threads:
        t.start()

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
        return HTMLResponse(content=index_file.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Trang chủ hệ thống ANPR Sông Tiền đang khởi động...</h1>")

@app.get("/scan/{session_uuid}", response_class=HTMLResponse)
def mobile_scan_page(session_uuid: str):
    mobile_file = STATIC_DIR / "mobile_scan.html"
    if mobile_file.exists():
        return HTMLResponse(content=mobile_file.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Trang quét CCCD đang được khởi tạo...</h1>")

@app.get("/api/server-info")
def get_server_info():
    lan_ip = get_lan_ip()
    return {
        "lan_ip": lan_ip,
        "port": settings.PORT,
        "base_url": get_public_base_url(),
    }

async def gen_frames(camera: CameraStream, request: Request):
    last_sent_time = 0.0
    while True:
        if await request.is_disconnected():
            break
        if camera.last_jpeg_time != last_sent_time:
            jpeg_bytes = camera.get_latest_jpeg()
            if jpeg_bytes is not None:
                last_sent_time = camera.last_jpeg_time
                header = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Content-Length: " + str(len(jpeg_bytes)).encode() + b"\r\n\r\n"
                )
                yield header + jpeg_bytes + b"\r\n"
                await asyncio.sleep(0.005)
                continue
        await asyncio.sleep(0.01)

@app.get("/stream/{cam_id}")
@app.get("/video_feed/{cam_id}")
async def video_feed(cam_id: str, request: Request):
    cam = cameras.get(cam_id)
    if not cam:
        raise HTTPException(status_code=404, detail="Camera không tồn tại")
    return StreamingResponse(
        gen_frames(cam, request),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )

@app.get("/api/status")
def get_status():
    cam_in_alive = bool(cameras.get("cam_in") and getattr(cameras["cam_in"], "is_alive", lambda: cameras["cam_in"].is_running)())
    cam_out_alive = bool(cameras.get("cam_out") and getattr(cameras["cam_out"], "is_alive", lambda: cameras["cam_out"].is_running)())
    return {
        "status": "ONLINE",
        "active_vehicles_in_yard": db_service.count_active_in_yard(),
        "waiting_cccd_count": db_service.count_waiting_cccd(),
        "total_sessions": len(db_service.get_all_sessions(limit=500)),
        "cameras": {
            "cam_in": cam_in_alive,
            "cam_out": cam_out_alive
        }
    }

@app.get("/api/sessions")
def get_sessions(limit: int = 50):
    base_url = get_public_base_url()
    sessions = db_service.get_all_sessions(limit=limit)
    for s in sessions:
        s["qr_url"] = f"{base_url}/scan/{s['session_uuid']}"
    return sessions

@app.get("/api/sessions/{session_uuid}")
def get_single_session(session_uuid: str):
    session_data = db_service.get_session(session_uuid)
    if not session_data:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên xe")
    session_data["qr_url"] = f"{get_public_base_url()}/scan/{session_uuid}"
    return session_data

@app.post("/api/sessions/manual-entry")
async def create_manual_entry(request: Request):
    """Tạo phiên xe vào thủ công (hỗ trợ trường hợp cần tạo nhanh QR cho xe vào mà không chờ camera)."""
    data = await request.json()
    plate_raw = (data.get("plate_number") or "").strip().upper()
    if not plate_raw:
        raise HTTPException(status_code=400, detail="Vui lòng nhập biển số xe")

    res = yard_tracker.process_detection(
        plate_number=plate_raw,
        direction="IN",
        camera_id="Thủ Công",
        confidence=1.0,
        skip_cooldown_check=True
    )
    if not res:
        raise HTTPException(status_code=400, detail="Không thể tạo phiên xe")

    sess = res["session"]
    qr_url = f"{get_public_base_url()}/scan/{sess['session_uuid']}"
    return {
        "status": "SUCCESS",
        "success": True,
        "session": sess,
        "qr_url": qr_url,
        "active_count": res.get("active_count", 0),
    }

@app.post("/api/sessions/{session_uuid}/scan-cccd")
async def scan_session_cccd(session_uuid: str, request: Request):
    """
    Nhận dữ liệu quét CCCD từ điện thoại theo thứ tự:
    - Bước 1: role = 'teacher' (Giáo viên)
    - Bước 2: role = 'student' (Học viên)
    Hỗ trợ cả chuỗi raw_qr trực tiếp từ mã QR trên thẻ CCCD hoặc dữ liệu nhập tay.
    """
    data = await request.json()
    role = (data.get("role") or "").strip().lower()
    raw_qr = data.get("raw_qr")

    if role not in ("teacher", "student"):
        raise HTTPException(status_code=400, detail="Vai trò không hợp lệ (chỉ chấp nhận 'teacher' hoặc 'student')")

    if raw_qr:
        parsed = parse_vietnam_cccd_qr(raw_qr)
        if not parsed.get("valid"):
            raise HTTPException(status_code=400, detail=parsed.get("error", "Mã QR CCCD không hợp lệ"))
        cccd = parsed["cccd"]
        full_name = parsed["full_name"]
        dob = parsed.get("dob", "")
        gender = parsed.get("gender", "")
        address = parsed.get("address", "")
    else:
        cccd = (data.get("cccd") or "").strip()
        full_name = (data.get("full_name") or "").strip()
        dob = (data.get("dob") or "").strip()
        gender = (data.get("gender") or "").strip()
        address = (data.get("address") or "").strip()
        if not cccd or not full_name:
            raise HTTPException(status_code=400, detail="Vui lòng nhập đầy đủ Số CCCD và Họ và Tên")

    prev_sess = db_service.get_session(session_uuid)
    if not prev_sess:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên xe")
    had_timer_before = bool(prev_sess.get("timer_started_at"))

    try:
        updated = db_service.update_session_cccd(
            session_uuid=session_uuid,
            role=role,
            cccd=cccd,
            full_name=full_name,
            dob=dob,
            gender=gender,
            address=address,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))

    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên xe")

    timer_just_started = (not had_timer_before) and bool(updated.get("timer_started_at"))
    updated["qr_url"] = f"{get_public_base_url()}/scan/{session_uuid}"
    active_cnt = db_service.count_active_in_yard()
    waiting_cnt = db_service.count_waiting_cccd()

    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(
            broadcast_ws({
                "event": "CCCD_SCANNED",
                "role": role,
                "timer_started": timer_just_started,
                "session": updated,
                "active_count": active_cnt,
                "waiting_cccd_count": waiting_cnt,
            }),
            main_event_loop
        )

    role_label = "Giáo viên" if role == "teacher" else "Học viên"
    next_step = "student" if (role == "teacher" and not updated.get("student_cccd")) else (
        "teacher" if (role == "student" and not updated.get("teacher_cccd")) else "done"
    )

    msg = f"Đã lưu CCCD {role_label}: {full_name} ({cccd})."
    if timer_just_started:
        msg += f" Đã đủ thông tin GV & HV — Bắt đầu tính giờ phiên lúc {updated.get('timer_started_at')}!"
    elif next_step == "student":
        msg += " Tiếp tục quét CCCD Học viên để bắt đầu tính giờ."

    return {
        "status": "SUCCESS",
        "success": True,
        "role": role,
        "next_step": next_step,
        "timer_started": timer_just_started,
        "message": msg,
        "session": updated,
    }

@app.post("/api/decode-cccd-qr-image")
async def decode_cccd_qr_image(request: Request):
    """Giải mã ảnh chụp thẻ CCCD bằng OpenCV phía máy chủ (dự phòng khi trình duyệt điện thoại không tự giải mã được)."""
    content_type = request.headers.get("content-type", "")
    image_bytes = b""

    if "application/json" in content_type:
        data = await request.json()
        b64_str = data.get("image_base64") or ""
        if "," in b64_str:
            b64_str = b64_str.split(",", 1)[1]
        try:
            image_bytes = base64.b64decode(b64_str)
        except Exception:
            raise HTTPException(status_code=400, detail="Dữ liệu ảnh base64 không hợp lệ")
    else:
        image_bytes = await request.body()

    if not image_bytes:
        raise HTTPException(status_code=400, detail="Không nhận được dữ liệu ảnh")

    raw_text = decode_qr_from_image_bytes(image_bytes)
    if not raw_text:
        raise HTTPException(
            status_code=422,
            detail="Không tìm thấy mã QR trên ảnh. Vui lòng chụp cận cảnh, rõ nét góc trên bên phải của thẻ CCCD."
        )

    parsed = parse_vietnam_cccd_qr(raw_text)
    if not parsed.get("valid"):
        raise HTTPException(status_code=400, detail=parsed.get("error", "Mã QR không phải CCCD hợp lệ"))

    return {"success": True, "parsed": parsed}

@app.put("/api/sessions/{session_uuid}")
async def update_single_session(session_uuid: str, request: Request):
    data = await request.json()
    plate_number = data.get("plate_number")
    in_time = data.get("in_time")
    out_time = data.get("out_time")
    teacher_name = data.get("teacher_name")
    teacher_cccd = data.get("teacher_cccd")
    student_name = data.get("student_name")
    student_cccd = data.get("student_cccd")

    updated = db_service.update_session(
        session_uuid=session_uuid,
        plate_number=plate_number,
        in_time=in_time,
        out_time=out_time,
        teacher_name=teacher_name,
        teacher_cccd=teacher_cccd,
        student_name=student_name,
        student_cccd=student_cccd,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên xe")

    learned = updated.pop("learned_correction", None)
    active_cnt = db_service.count_active_in_yard()

    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(
            broadcast_ws({
                "event": "SESSION_UPDATED",
                "session": updated,
                "active_count": active_cnt
            }),
            main_event_loop
        )

    msg = f"Đã cập nhật phiên xe {updated.get('plate_number')}."
    if learned:
        msg += f" Hệ thống đã tự động ghi nhớ quy tắc sửa lỗi [{learned}] cho các lần nhận diện sau!"

    return {
        "status": "SUCCESS",
        "success": True,
        "message": msg,
        "learned_correction": learned,
        "session": updated,
        "active_count": active_cnt
    }

@app.get("/api/corrections")
def get_learned_corrections():
    return db_service.get_all_corrections()

@app.delete("/api/sessions/{session_uuid}")
def delete_single_session(session_uuid: str):
    session_data = db_service.delete_session(session_uuid)
    if not session_data:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên xe")

    # Xóa các file ảnh liên quan đến phiên này khỏi đĩa
    for img_key in ["in_overview_img", "in_plate_img", "out_overview_img", "out_plate_img"]:
        img_url = session_data.get(img_key)
        if img_url and isinstance(img_url, str) and img_url.startswith("/recordings/"):
            filename = img_url.split("/")[-1]
            file_path = RECORDINGS_DIR / filename
            try:
                file_path.unlink(missing_ok=True)
            except Exception:
                pass

    active_cnt = db_service.count_active_in_yard()
    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(
            broadcast_ws({
                "event": "SESSION_DELETED",
                "session_uuid": session_uuid,
                "active_count": active_cnt
            }),
            main_event_loop
        )

    return {
        "status": "SUCCESS",
        "success": True,
        "message": f"Đã xóa phiên xe {session_data.get('plate_number')}",
        "active_count": active_cnt
    }

@app.get("/api/vehicles")
def get_vehicles():
    return db_service.get_registered_plates()

@app.post("/api/vehicles")
async def add_vehicle(request: Request):
    data = await request.json()
    plate = data.get("plate_number")
    owner = data.get("owner_info", "Xe tập lái Sông Tiền")
    if not plate:
        raise HTTPException(status_code=400, detail="Thiếu biển số xe")
    db_service.register_vehicle(plate, owner)
    return {"status": "SUCCESS", "message": f"Đã đăng ký xe {plate}", "vehicles": db_service.get_registered_plates()}

@app.get("/api/active_count")
def get_active_count():
    return {"active_in_yard": db_service.count_active_in_yard()}

@app.post("/api/sessions/clear")
def clear_sessions():
    db_service.clear_all_sessions()
    cooldown_mgr.clear()
    for tracker in trackers.values():
        tracker.reset()

    # Xóa toàn bộ file ảnh chụp xe và biển số trong thư mục recordings
    deleted_files = 0
    try:
        for f in RECORDINGS_DIR.glob("*.jpg"):
            try:
                f.unlink(missing_ok=True)
                deleted_files += 1
            except Exception as e:
                print(f"[Clear] Lỗi xóa file {f.name}: {e}")
    except Exception as e:
        print(f"[Clear] Lỗi quét thư mục ảnh: {e}")

    if main_event_loop and main_event_loop.is_running():
        asyncio.run_coroutine_threadsafe(
            broadcast_ws({"event": "DATA_CLEARED", "active_count": 0, "sessions": []}),
            main_event_loop
        )
    return {
        "status": "SUCCESS",
        "success": True,
        "message": f"Đã xóa toàn bộ dữ liệu lịch sử xe, reset cooldown và đã xóa {deleted_files} file ảnh lưu trữ."
    }

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.append(websocket)
    try:
        init_payload = {
            "event": "INITIAL_STATE",
            "active_count": db_service.count_active_in_yard(),
            "sessions": db_service.get_all_sessions(limit=20)
        }
        await websocket.send_text(json.dumps(init_payload))
        while True:
            await websocket.receive_text()
    except (WebSocketDisconnect, ConnectionResetError):
        pass
    finally:
        if websocket in active_connections:
            active_connections.remove(websocket)
