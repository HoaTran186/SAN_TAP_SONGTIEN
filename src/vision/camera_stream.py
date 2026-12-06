import os
# Smooth WAN RTSP options (TCP transport with jitter absorption buffer, no nobuffer drop)
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp|reorder_queue_size;10|max_delay;500000|buffer_size;4096000"
import cv2
import time
import threading
import numpy as np
from typing import Optional, Union

class CameraStream:
    def __init__(
        self,
        source: Union[int, str],
        name: str = "camera",
        preview_width: int = 800,
        sub_source: Optional[str] = None
    ):
        self.source = source
        self.sub_source = sub_source.strip() if isinstance(sub_source, str) and sub_source.strip() else None
        self.name = name
        self.preview_width = preview_width

        self.cap: Optional[cv2.VideoCapture] = None
        self.sub_cap: Optional[cv2.VideoCapture] = None
        self.current_full_frame: Optional[np.ndarray] = None     # Full 2K for ANPR
        self.current_jpeg_bytes: Optional[bytes] = None          # Pre-encoded fast JPEG for web
        
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._preview_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.frame_ready_event = threading.Event()
        self.last_frame_time: float = 0.0
        self.last_jpeg_time: float = 0.0
        self.overlay_fn = None

    def set_overlay_fn(self, fn):
        self.overlay_fn = fn

    def start(self):
        if self.is_running:
            return
        self.is_running = True
        self._thread = threading.Thread(target=self._capture_worker, daemon=True)
        self._thread.start()
        self._preview_thread = threading.Thread(target=self._preview_worker, daemon=True)
        self._preview_thread.start()

    def _open_capture(self, custom_src: Optional[Union[int, str]] = None) -> Optional[cv2.VideoCapture]:
        src = custom_src if custom_src is not None else self.source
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
        """Luồng chuyên biệt CHỈ đọc RTSP (không resize/nén JPEG) để không bao giờ rớt gói tin."""
        reconnect_delay = 2.0

        while self.is_running:
            if self.cap is None or not self.cap.isOpened():
                self.cap = self._open_capture()
                if self.cap is None or not self.cap.isOpened():
                    self._update_placeholder("Đang kết nối camera...")
                    time.sleep(reconnect_delay)
                    continue

            ret, frame = self.cap.read()
            if ret and frame is not None:
                with self._lock:
                    self.current_full_frame = frame
                    self.last_frame_time = time.time()
            else:
                if self.cap:
                    self.cap.release()
                    self.cap = None
                self._update_placeholder("Mất tín hiệu camera - Đang kết nối lại...")
                time.sleep(reconnect_delay)

    def _preview_worker(self):
        """
        Luồng xem trước cho web:
        - Nếu có sub_source (luồng phụ RTSP): đọc trực tiếp từ luồng phụ (siêu nhẹ CPU, không cần resize ảnh 2K).
        - Nếu không có sub_source: tự động dùng luồng chính và resize mịn (INTER_LINEAR).
        """
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, 75]
        target_interval = 1.0 / 20.0
        last_encoded_frame_time = 0.0
        sub_fail_count = 0

        while self.is_running:
            t0 = time.time()
            preview = None
            ftime = t0

            # Ưu tiên đọc từ luồng phụ (Sub-stream) nếu được cấu hình
            if self.sub_source and sub_fail_count < 5:
                if self.sub_cap is None or not self.sub_cap.isOpened():
                    self.sub_cap = self._open_capture(self.sub_source)
                if self.sub_cap is not None and self.sub_cap.isOpened():
                    ret, sub_frame = self.sub_cap.read()
                    if ret and sub_frame is not None:
                        sub_fail_count = 0
                        preview = sub_frame
                        ftime = time.time()
                    else:
                        sub_fail_count += 1
                        if self.sub_cap:
                            self.sub_cap.release()
                            self.sub_cap = None
                else:
                    sub_fail_count += 1

            # Fallback sang luồng chính nếu chưa cấu hình hoặc luồng phụ không mở được
            if preview is None:
                with self._lock:
                    frame = self.current_full_frame
                    main_ftime = self.last_frame_time

                if frame is not None and main_ftime != last_encoded_frame_time:
                    last_encoded_frame_time = main_ftime
                    ftime = main_ftime
                    h, w = frame.shape[:2]
                    if w > self.preview_width:
                        scale = self.preview_width / float(w)
                        preview = cv2.resize(frame, (self.preview_width, int(h * scale)), interpolation=cv2.INTER_LINEAR)
                    else:
                        preview = frame

            if preview is not None:
                if self.overlay_fn is not None:
                    try:
                        preview = self.overlay_fn(preview.copy())
                    except Exception:
                        pass

                ok, buf = cv2.imencode(".jpg", preview, encode_params)
                if ok:
                    jpeg_bytes = buf.tobytes()
                    with self._lock:
                        self.current_jpeg_bytes = jpeg_bytes
                        self.last_jpeg_time = ftime
                    self.frame_ready_event.set()

            elapsed = time.time() - t0
            sleep_time = target_interval - elapsed
            if sleep_time > 0.002:
                time.sleep(sleep_time)
            else:
                time.sleep(0.002)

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
        with self._lock:
            return self.current_jpeg_bytes

    def read(self) -> Optional[np.ndarray]:
        # Không copy mảng 2K để tránh tốn băng thông RAM/CPU (frame gốc không bị ghi đè tại chỗ)
        with self._lock:
            return self.current_full_frame

    def is_alive(self) -> bool:
        return self.is_running and (self._thread is not None and self._thread.is_alive())

    def stop(self):
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._preview_thread and self._preview_thread.is_alive():
            self._preview_thread.join(timeout=1.0)
        if self.cap:
            self.cap.release()
        if self.sub_cap:
            self.sub_cap.release()
