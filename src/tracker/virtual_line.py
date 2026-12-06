import cv2
import numpy as np
from typing import Tuple, Optional

def ccw(A: Tuple[float, float], B: Tuple[float, float], C: Tuple[float, float]) -> bool:
    return (C[1] - A[1]) * (B[0] - A[0]) > (B[1] - A[1]) * (C[0] - A[0])

def line_intersect(
    A: Tuple[float, float],
    B: Tuple[float, float],
    C: Tuple[float, float],
    D: Tuple[float, float]
) -> bool:
    """Returns True if line segment AB and line segment CD intersect."""
    return ccw(A, C, D) != ccw(B, C, D) and ccw(A, B, C) != ccw(A, B, D)

class VirtualLine:
    """
    Virtual Tripwire Line for Smart Gate Access Control.
    Detects when a vehicle's trajectory crosses the gate line and determines direction (IN / OUT).
    """
    def __init__(
        self,
        name: str = "VẠCH ĐIỀU KHIỂN CỔNG",
        p1: Tuple[float, float] = (0.05, 0.65),
        p2: Tuple[float, float] = (0.95, 0.65),
        is_normalized: bool = True
    ):
        self.name = name
        self.p1_norm = p1
        self.p2_norm = p2
        self.is_normalized = is_normalized
        self.last_trigger_time: float = 0.0
        self.trigger_color_duration: float = 2.5
        self.last_triggered_label: Optional[str] = None

    def get_pixel_coords(self, frame_w: int, frame_h: int) -> Tuple[Tuple[int, int], Tuple[int, int]]:
        if self.is_normalized:
            pt1 = (int(self.p1_norm[0] * frame_w), int(self.p1_norm[1] * frame_h))
            pt2 = (int(self.p2_norm[0] * frame_w), int(self.p2_norm[1] * frame_h))
            return pt1, pt2
        return (int(self.p1_norm[0]), int(self.p1_norm[1])), (int(self.p2_norm[0]), int(self.p2_norm[1]))

    def check_crossing(
        self,
        p_old: Tuple[float, float],
        p_new: Tuple[float, float],
        frame_w: int,
        frame_h: int
    ) -> Optional[str]:
        """
        Checks if vehicle movement from p_old to p_new crosses this virtual line.
        Returns 'IN', 'OUT', or None.
        """
        line_pt1, line_pt2 = self.get_pixel_coords(frame_w, frame_h)

        # Check segment intersection
        if not line_intersect(p_old, p_new, line_pt1, line_pt2):
            return None

        # Cross product to determine crossing direction
        AB_x = line_pt2[0] - line_pt1[0]
        AB_y = line_pt2[1] - line_pt1[1]

        V_x = p_new[0] - p_old[0]
        V_y = p_new[1] - p_old[1]

        cross = (AB_x * V_y) - (AB_y * V_x)

        if cross > 0:
            return "IN"
        elif cross < 0:
            return "OUT"
        return "IN"

    def trigger(self, label: str, now: float):
        self.last_trigger_time = now
        self.last_triggered_label = label

    def draw(
        self,
        frame: np.ndarray,
        current_time: float = 0.0
    ) -> np.ndarray:
        """Draws the virtual line and live crossing status onto the video frame."""
        if frame is None or frame.size == 0:
            return frame

        h, w = frame.shape[:2]
        pt1, pt2 = self.get_pixel_coords(w, h)

        is_triggered = (current_time - self.last_trigger_time) < self.trigger_color_duration

        if is_triggered:
            line_color = (0, 70, 255)  # Bright Orange/Red when active (BGR)
            thickness = 3
            status_text = f"CẮT VẠCH: {self.last_triggered_label or 'XÁC NHẬN XE QUA'}"
        else:
            line_color = (0, 240, 255)  # Neon Yellow/Cyan when standby (BGR)
            thickness = 2
            status_text = f"{self.name}"

        # Draw line & endpoints
        cv2.line(frame, pt1, pt2, line_color, thickness, cv2.LINE_AA)
        cv2.circle(frame, pt1, 6, line_color, -1)
        cv2.circle(frame, pt2, 6, line_color, -1)

        # Draw label badge at line midpoint
        mid_x = (pt1[0] + pt2[0]) // 2
        mid_y = (pt1[1] + pt2[1]) // 2 - 12

        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.52
        (text_w, text_h), _ = cv2.getTextSize(status_text, font, font_scale, 1)

        cv2.rectangle(
            frame,
            (mid_x - text_w // 2 - 8, mid_y - text_h - 6),
            (mid_x + text_w // 2 + 8, mid_y + 5),
            (15, 23, 42),
            -1
        )
        cv2.rectangle(
            frame,
            (mid_x - text_w // 2 - 8, mid_y - text_h - 6),
            (mid_x + text_w // 2 + 8, mid_y + 5),
            line_color,
            1
        )
        cv2.putText(
            frame,
            status_text,
            (mid_x - text_w // 2, mid_y - 2),
            font,
            font_scale,
            (255, 255, 255) if not is_triggered else (0, 255, 255),
            1,
            cv2.LINE_AA
        )

        return frame
