import os
import cv2
import time
import threading
import numpy as np
from typing import Optional, Union, Tuple

# Force TCP for RTSP to prevent packet corruption and artifacts
os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"

class CameraStream:
    def __init__(self, source: Union[int, str], name: str = "camera", preview_width: int = 960):
        self.source = source
        self.name = name
        self.preview_width = preview_width
        self.cap: Optional[cv2.VideoCapture] = None
        self.current_frame: Optional[np.ndarray] = None          # Full resolution
        self.preview_frame: Optional[np.ndarray] = None          # Downscaled for web
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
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
            return cap
        except Exception:
            return None

    def _capture_worker(self):
        reconnect_delay = 2.0
        while self.is_running:
            if self.cap is None or not self.cap.isOpened():
                self.cap = self._open_capture()
                if self.cap is None or not self.cap.isOpened():
                    with self._lock:
                        placeholder = self._generate_placeholder_frame("Đang kết nối camera...")
                        self.current_frame = placeholder
                        self.preview_frame = placeholder
                    time.sleep(reconnect_delay)
                    continue

            # Read latest frame
            ret, frame = self.cap.read()
            if ret and frame is not None:
                h, w = frame.shape[:2]
                # Prepare preview frame
                if w > self.preview_width:
                    scale = self.preview_width / float(w)
                    preview = cv2.resize(frame, (self.preview_width, int(h * scale)), interpolation=cv2.INTER_AREA)
                else:
                    preview = frame

                with self._lock:
                    self.current_frame = frame
                    self.preview_frame = preview
                    self.last_frame_time = time.time()
                time.sleep(0.01)
            else:
                # Disconnected or EOF
                if self.cap:
                    self.cap.release()
                    self.cap = None
                with self._lock:
                    placeholder = self._generate_placeholder_frame("Mất tín hiệu camera - Đang kết nối lại...")
                    self.current_frame = placeholder
                    self.preview_frame = placeholder
                time.sleep(reconnect_delay)

    def _generate_placeholder_frame(self, status_text: str = "STANDBY") -> np.ndarray:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frame[:] = (25, 30, 40)
        cv2.rectangle(frame, (10, 10), (630, 470), (50, 65, 85), 2)
        cv2.putText(frame, f"[{self.name.upper()}]", (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 220, 180), 2)
        
        src_display = str(self.source)
        if len(src_display) > 45:
            src_display = src_display[:20] + "..." + src_display[-22:]
        cv2.putText(frame, f"Nguon: {src_display}", (30, 90),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (180, 180, 180), 1)

        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        cv2.putText(frame, f"Thoi gian: {timestamp}", (30, 130),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (140, 200, 255), 1)

        cv2.putText(frame, f"TRANG THAI: {status_text}", (30, 440),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.65, (50, 180, 255), 2)
        return frame

    def read(self) -> Optional[np.ndarray]:
        """Returns full resolution frame (e.g. 2560x1440)."""
        with self._lock:
            return self.current_frame.copy() if self.current_frame is not None else None

    def read_preview(self) -> Optional[np.ndarray]:
        """Returns optimized preview frame for web streaming."""
        with self._lock:
            return self.preview_frame.copy() if self.preview_frame is not None else None

    def stop(self):
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self.cap:
            self.cap.release()
