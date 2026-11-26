import cv2
import time
import threading
import numpy as np
from typing import Optional, Union

class CameraStream:
    def __init__(self, source: Union[int, str], name: str = "camera"):
        self.source = source
        self.name = name
        self.cap: Optional[cv2.VideoCapture] = None
        self.current_frame: Optional[np.ndarray] = None
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._is_synthetic = False

    def start(self):
        if self.is_running:
            return
        self.is_running = True
        
        # Parse source (int for USB webcam, or string for RTSP / file)
        src = self.source
        if isinstance(src, str) and src.isdigit():
            src = int(src)
            
        try:
            self.cap = cv2.VideoCapture(src)
        except Exception:
            self.cap = None

        self._thread = threading.Thread(target=self._update_loop, daemon=True)
        self._thread.start()

    def _update_loop(self):
        while self.is_running:
            if self.cap and self.cap.isOpened():
                ret, frame = self.cap.read()
                if ret and frame is not None:
                    with self._lock:
                        self.current_frame = frame
                    time.sleep(0.01)
                    continue
                else:
                    # Video looped or disconnected
                    if isinstance(self.source, str) and not self.source.startswith("rtsp"):
                        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        time.sleep(0.05)
                        continue

            # Fallback synthetic frame if camera not physically connected
            with self._lock:
                self.current_frame = self._generate_placeholder_frame()
            time.sleep(0.1)

    def _generate_placeholder_frame(self) -> np.ndarray:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        frame[:] = (30, 35, 45)  # Dark slate background
        
        # Grid lines
        cv2.rectangle(frame, (10, 10), (630, 470), (60, 70, 90), 2)
        cv2.putText(frame, f"[CAMERA: {self.name.upper()}]", (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 200), 2)
        cv2.putText(frame, f"Source: {self.source}", (30, 90),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (180, 180, 180), 1)
        
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        cv2.putText(frame, f"Time: {timestamp}", (30, 130),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (140, 200, 255), 1)
        
        cv2.putText(frame, "STATUS: STANDBY / READY", (30, 440),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 220, 120), 2)
        return frame

    def read(self) -> Optional[np.ndarray]:
        with self._lock:
            return self.current_frame.copy() if self.current_frame is not None else None

    def stop(self):
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self.cap:
            self.cap.release()
