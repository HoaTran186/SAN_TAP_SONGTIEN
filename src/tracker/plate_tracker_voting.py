import time
from typing import List, Tuple, Dict, Optional, Any
from collections import Counter
from src.config import settings
from src.database.db_service import db_service
from src.tracker.virtual_line import VirtualLine

def compute_iou(boxA: Tuple[int, int, int, int], boxB: Tuple[int, int, int, int]) -> float:
    # box = (x, y, w, h)
    xA = max(boxA[0], boxB[0])
    yA = max(boxA[1], boxB[1])
    xB = min(boxA[0] + boxA[2], boxB[0] + boxB[2])
    yB = min(boxA[1] + boxA[3], boxB[1] + boxB[3])

    interArea = max(0, xB - xA) * max(0, yB - yA)
    boxAArea = boxA[2] * boxA[3]
    boxBArea = boxB[2] * boxB[3]

    unionArea = float(boxAArea + boxBArea - interArea)
    return interArea / unionArea if unionArea > 0 else 0.0

class TrackedVehicle:
    def __init__(self, track_id: int, bbox: Tuple[int, int, int, int], initial_time: float):
        self.track_id = track_id
        self.bbox = bbox
        self.last_update = initial_time
        self.frames_since_seen = 0
        self.hits = 1
        self.candidates: List[Tuple[str, float]] = []  # [(plate_str, conf), ...]
        self.trajectory: List[Tuple[float, float]] = []  # [(xc, y_bottom), ...]
        self.committed_plate: Optional[str] = None
        self.committed_at: Optional[float] = None
        self.line_crossed: bool = False
        self.cross_direction: Optional[str] = None

        # 6-Stage Pipeline state
        self.best_crop: Optional[Any] = None
        self.best_frame: Optional[Any] = None
        self.best_crop_quality: float = 0.0
        self.best_bbox: Tuple[int, int, int, int] = bbox
        self.direction: Optional[str] = None
        self.direction_confirmed: bool = False
        self.ocr_done: bool = False
        self.committed: bool = False

        # Record initial bottom-center of bounding box
        x, y, w, h = bbox
        self.trajectory.append((x + w / 2.0, float(y + h)))

    def update_best_crop(self, frame: Any, bbox: Tuple[int, int, int, int]):
        if frame is None or getattr(frame, "size", 0) == 0:
            return
        x, y, w, h = bbox
        fh, fw = frame.shape[:2]
        pad_x = int(w * 0.08)
        pad_y = int(h * 0.08)
        x1 = max(0, x - pad_x)
        y1 = max(0, y - pad_y)
        x2 = min(fw, x + w + pad_x)
        y2 = min(fh, y + h + pad_y)
        crop = frame[y1:y2, x1:x2]
        if crop.size == 0:
            return

        area = w * h
        if area > self.best_crop_quality or self.best_crop is None:
            self.best_crop = crop.copy()
            self.best_frame = frame.copy()
            self.best_crop_quality = float(area)
            self.best_bbox = bbox

    def evaluate_direction(
        self,
        default_direction: str,
        virtual_line: Optional[Any] = None,
        frame_shape: Optional[Tuple[int, int]] = None
    ) -> Optional[str]:
        """
        Hướng của xe được cố định theo camera nhận diện:
        - Camera Cổng Vào (cam_in) -> Luôn là IN (VÀO)
        - Camera Cổng Ra (cam_out) -> Luôn là OUT (RA)
        Không cần phân tích vector chuyển động hay vẽ vạch ảo.
        """
        self.direction = default_direction
        self.direction_confirmed = True
        return self.direction

    def update_position(self, bbox: Tuple[int, int, int, int], current_time: float):
        self.bbox = bbox
        self.last_update = current_time
        self.frames_since_seen = 0
        x, y, w, h = bbox
        self.trajectory.append((x + w / 2.0, float(y + h)))
        if len(self.trajectory) > 30:
            self.trajectory.pop(0)

    def add_reading(self, plate_str: str, conf: float):
        self.candidates.append((plate_str, conf))
        if len(self.candidates) > settings.VOTING_WINDOW_SIZE:
            self.candidates.pop(0)

    def vote(self, min_hits: int = 1) -> Optional[str]:
        """
        Majority voting over accumulated OCR candidates.
        """
        if self.committed_plate is not None:
            return None  # Already committed for this track

        if not self.candidates:
            return None

        # Count frequencies
        counts = Counter([p for p, _ in self.candidates])
        most_common_plate, freq = counts.most_common(1)[0]

        winning_confs = [c for p, c in self.candidates if p == most_common_plate]
        avg_conf = sum(winning_confs) / len(winning_confs)

        # Fast-track: registered vehicles with high confidence commit on 1st hit
        is_registered = most_common_plate in db_service.get_registered_plates()
        required_hits = 1 if (is_registered and avg_conf >= 0.70) else min_hits

        # Commit if frequency threshold and confidence met
        if freq >= required_hits and avg_conf >= 0.20:
            self.committed_plate = most_common_plate
            self.committed_at = time.time()
            return most_common_plate

        return None

class MultiFramePlateTrackerVoting:
    """
    Stage 4: Multi-frame Tracking, Trajectory & Majority Voting
    Associates vehicle bounding boxes over consecutive frames via trajectory tracking,
    aggregates OCR candidate readings, and casts majority votes upon Virtual Line crossing or threshold.
    """
    def __init__(
        self,
        iou_thresh: float = settings.TRACK_IOU_THRESHOLD,
        max_age_frames: int = settings.TRACK_MAX_AGE_FRAMES,
        min_hits: int = settings.VOTING_MIN_HITS,
        virtual_line: Optional[VirtualLine] = None
    ):
        self.iou_thresh = iou_thresh
        self.max_age_frames = max_age_frames
        self.min_hits = min_hits
        self.virtual_line = virtual_line
        self.next_track_id = 1
        self.tracks: Dict[int, TrackedVehicle] = {}

    def update(
        self,
        detections: List[Tuple[Tuple[int, int, int, int], Optional[str], float]],
        frame_shape: Optional[Tuple[int, int]] = None,
        now: float = None
    ) -> List[Tuple[int, str]]:
        """
        Args:
            detections: List of ((x, y, w, h), plate_str_or_None, confidence)
            frame_shape: (frame_height, frame_width) for virtual line crossing calculation
            now: Current timestamp
        Returns:
            List of (track_id, newly_committed_plate_str)
        """
        current_time = now if now is not None else time.time()
        committed_events = []

        # Age existing tracks
        for track in self.tracks.values():
            track.frames_since_seen += 1

        matched_track_ids = set()
        unmatched_detections = []

        # Associate detections with existing tracks using IOU + Center Distance
        for det_box, plate_str, conf in detections:
            best_score = 0.0
            best_track_id = None
            det_cx = det_box[0] + det_box[2] / 2.0
            det_cy = det_box[1] + det_box[3] / 2.0

            for tid, track in self.tracks.items():
                if tid in matched_track_ids:
                    continue
                iou = compute_iou(det_box, track.bbox)
                trk_cx = track.bbox[0] + track.bbox[2] / 2.0
                trk_cy = track.bbox[1] + track.bbox[3] / 2.0
                dist = ((det_cx - trk_cx)**2 + (det_cy - trk_cy)**2) ** 0.5
                max_dim = max(det_box[2], track.bbox[2], 60)

                # Score combines IOU and spatial proximity
                if iou >= self.iou_thresh:
                    score = iou + 1.0  # Priority to direct IOU
                elif dist <= max_dim * 1.5:
                    score = 1.0 - (dist / (max_dim * 1.5))
                else:
                    score = 0.0

                if score > best_score:
                    best_score = score
                    best_track_id = tid

            if best_track_id is not None and best_score > 0.0:
                matched_track_ids.add(best_track_id)
                track = self.tracks[best_track_id]
                track.update_position(det_box, current_time)

                if plate_str:
                    track.add_reading(plate_str, conf)

                # Check virtual line crossing
                if self.virtual_line is not None and frame_shape is not None and not track.line_crossed:
                    frame_h, frame_w = frame_shape
                    if len(track.trajectory) >= 2:
                        p_old = track.trajectory[-2]
                        p_new = track.trajectory[-1]
                        cross_res = self.virtual_line.check_crossing(p_old, p_new, frame_w, frame_h)
                        if cross_res:
                            track.line_crossed = True
                            track.cross_direction = cross_res
                            winner = track.vote(min_hits=1)
                            if winner:
                                self.virtual_line.trigger(f"{winner} ({cross_res})", current_time)
                                committed_events.append((best_track_id, winner))

                # Standard fallback voting if line not crossed or virtual line not active
                if track.committed_plate is None:
                    winner = track.vote(self.min_hits)
                    if winner:
                        committed_events.append((best_track_id, winner))
            else:
                unmatched_detections.append((det_box, plate_str, conf))

        # Create new tracks for unmatched detections
        for det_box, plate_str, conf in unmatched_detections:
            tid = self.next_track_id
            self.next_track_id += 1
            new_track = TrackedVehicle(tid, det_box, current_time)
            if plate_str:
                new_track.add_reading(plate_str, conf)
                winner = new_track.vote(self.min_hits)
                if winner:
                    committed_events.append((tid, winner))
            self.tracks[tid] = new_track

        # Remove dead tracks older than max_age_frames
        dead_ids = [tid for tid, t in self.tracks.items() if t.frames_since_seen > self.max_age_frames]
        for tid in dead_ids:
            del self.tracks[tid]

        return committed_events

    def update_pipeline(
        self,
        boxes: List[Tuple[Tuple[int, int, int, int], float]],
        frame: Optional[Any] = None,
        default_direction: str = "IN",
        now: Optional[float] = None
    ) -> List[TrackedVehicle]:
        """
        Step 2 & 3 of ANPR Pipeline:
        - Associates detection boxes with tracks over frames.
        - Updates trajectory and best resolution crop.
        - Confirms movement direction.
        Returns tracks ready for Step 4 (OCR).
        """
        current_time = now if now is not None else time.time()
        fh, fw = frame.shape[:2] if frame is not None and hasattr(frame, "shape") else (720, 1280)

        for track in self.tracks.values():
            track.frames_since_seen += 1

        matched_track_ids = set()
        unmatched_boxes = []

        for det_box, conf in boxes:
            best_score = 0.0
            best_track_id = None
            det_cx = det_box[0] + det_box[2] / 2.0
            det_cy = det_box[1] + det_box[3] / 2.0

            for tid, track in self.tracks.items():
                if tid in matched_track_ids:
                    continue
                iou = compute_iou(det_box, track.bbox)
                trk_cx = track.bbox[0] + track.bbox[2] / 2.0
                trk_cy = track.bbox[1] + track.bbox[3] / 2.0
                dist = ((det_cx - trk_cx)**2 + (det_cy - trk_cy)**2) ** 0.5
                max_dim = max(det_box[2], track.bbox[2], 60)

                if iou >= self.iou_thresh:
                    score = iou + 1.0
                elif dist <= max_dim * 1.5:
                    score = 1.0 - (dist / (max_dim * 1.5))
                else:
                    score = 0.0

                if score > best_score:
                    best_score = score
                    best_track_id = tid

            if best_track_id is not None and best_score > 0.0:
                matched_track_ids.add(best_track_id)
                track = self.tracks[best_track_id]
                track.hits += 1
                track.update_position(det_box, current_time)
                if frame is not None:
                    track.update_best_crop(frame, det_box)
                track.evaluate_direction(default_direction, self.virtual_line, (fh, fw))
            else:
                unmatched_boxes.append((det_box, conf))

        for det_box, conf in unmatched_boxes:
            tid = self.next_track_id
            self.next_track_id += 1
            new_track = TrackedVehicle(tid, det_box, current_time)
            if frame is not None:
                new_track.update_best_crop(frame, det_box)
            new_track.evaluate_direction(default_direction, self.virtual_line, (fh, fw))
            self.tracks[tid] = new_track

        # Dead track cleanup
        dead_ids = [tid for tid, t in self.tracks.items() if t.frames_since_seen > self.max_age_frames]
        for tid in dead_ids:
            del self.tracks[tid]

        # Return tracks ready for OCR: direction confirmed, ocr not done, not committed
        return [
            t for t in self.tracks.values()
            if t.direction_confirmed and not t.ocr_done and not t.committed and t.best_crop is not None
        ]

    def suppress_plate(self, plate_str: str):
        """
        Khóa chéo / hủy ngay các track trên camera này nếu khớp với biển số vừa được bắt:
        Đảm bảo camera này không cần quét lại hoặc bắt lại chiếc xe đó nữa.
        """
        norm_target = plate_str.replace("-", "").replace(".", "").replace(" ", "").upper()
        dead_ids = []
        for tid, t in self.tracks.items():
            for cand, _ in t.candidates:
                cand_norm = cand.replace("-", "").replace(".", "").replace(" ", "").upper()
                if cand_norm == norm_target:
                    t.committed = True
                    dead_ids.append(tid)
                    break
        for tid in dead_ids:
            if tid in self.tracks:
                del self.tracks[tid]

    def reset(self):
        self.tracks.clear()
        self.next_track_id = 1
