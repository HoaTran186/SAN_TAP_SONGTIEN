import os
import cv2
import time
import threading
import numpy as np
from typing import Optional, Union, Tuple

# Low-latency, zero-buffer RTSP FFmpeg capture options
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|fflags;nobuffer|flags;low_delay|max_delay;0"

class CameraStream:
    def __init__(self, source: Union[int, str], name: str = "camera", preview_width: int = 720, target_fps: int = 25):
        self.source = source
        self.name = name
        self.preview_width = preview_width
        self.target_fps = target_fps
        self.frame_interval = 1.0 / target_fps

        self.cap: Optional[cv2.VideoCapture] = None
        self.current_full_frame: Optional[np.ndarray] = None     # Full 2K for plate OCR
        self.current_jpeg_bytes: Optional[bytes] = None          # Pre-encoded fast JPEG for web
        
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.frame_ready_event = threading.Event()
        self.last_frame_time: float = 0.0

    def start(self):
        if self.is_running:
            return
        self.is_running = True
        self._thread = threading.Thread(target=self._capture_worker, daemon=True)
        self._thread.start()

    def _open_capture(self) -> Optional[cv2.VideoCapture]:
        src = self.source
        if isinstance(src, str) and src.isdigit():
            src = int(src)
        try:
            if isinstance(src, str) and src.startswith("rtsp"):
                cap = cv2.VideoCapture(src, cv2.CAP_FFMPEG)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            else:
                cap = cv2.VideoCapture(src)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return cap
        except Exception:
            return None

    def _capture_worker(self):
        reconnect_delay = 2.0
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, 65]

        while self.is_running:
            if self.cap is None or not self.cap.isOpened():
                self.cap = self._open_capture()
                if self.cap is None or not self.cap.isOpened():
                    self._update_placeholder("Đang kết nối camera...")
                    time.sleep(reconnect_delay)
                    continue

            # Read latest frame from camera
            ret, frame = self.cap.read()
            if ret and frame is not None:
                h, w = frame.shape[:2]
                
                # Fast linear downscale for smooth web preview
                if w > self.preview_width:
                    scale = self.preview_width / float(w)
                    preview = cv2.resize(frame, (self.preview_width, int(h * scale)), interpolation=cv2.INTER_LINEAR)
                else:
                    preview = frame

                # Pre-encode JPEG once for all web clients
                ok, buf = cv2.imencode(".jpg", preview, encode_params)
                if ok:
                    jpeg_bytes = buf.tobytes()
                    with self._lock:
                        self.current_full_frame = frame
                        self.current_jpeg_bytes = jpeg_bytes
                        self.last_frame_time = time.time()
                    self.frame_ready_event.set()
                
                # Yield CPU briefly to prevent thread starvation
                time.sleep(0.005)
            else:
                # Connection lost
                if self.cap:
                    self.cap.release()
                    self.cap = None
                self._update_placeholder("Mất tín hiệu camera - Đang kết nối lại...")
                time.sleep(reconnect_delay)

    def _update_placeholder(self, status_text: str):
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        frame[:] = (20, 25, 35)
        cv2.rectangle(frame, (8, 8), (632, 352), (40, 50, 70), 2)
        cv2.putText(frame, f"[{self.name.upper()}]", (25, 45),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 180), 2)
        
        src_display = str(self.source)
        if len(src_display) > 40:
            src_display = src_display[:18] + "..." + src_display[-20:]
        cv2.putText(frame, f"Source: {src_display}", (25, 80),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (170, 170, 170), 1)

        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        cv2.putText(frame, f"Time: {timestamp}", (25, 115),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (130, 190, 255), 1)

        cv2.putText(frame, status_text, (25, 320),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (50, 180, 255), 2)

        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 60])
        if ok:
            with self._lock:
                self.current_full_frame = frame
                self.current_jpeg_bytes = buf.tobytes()
            self.frame_ready_event.set()

    def get_latest_jpeg(self) -> Optional[bytes]:
        """Returns pre-encoded lightweight JPEG bytes immediately (0ms encode time)."""
        with self._lock:
            return self.current_jpeg_bytes

    def read(self) -> Optional[np.ndarray]:
        """Returns full resolution frame (2560x1440) for plate OCR."""
        with self._lock:
            return self.current_full_frame.copy() if self.current_full_frame is not None else None

    def stop(self):
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self.cap:
            self.cap.release()
