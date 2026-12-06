import unittest
import time
from src.tracker.plate_tracker_voting import MultiFramePlateTrackerVoting, compute_iou
from src.vision.plate_cooldown import PlateCooldownManager

class TestTrackingVoting(unittest.TestCase):
    def test_compute_iou(self):
        box1 = (100, 100, 50, 50)
        box2 = (100, 100, 50, 50)
        self.assertAlmostEqual(compute_iou(box1, box2), 1.0)

        box3 = (200, 200, 50, 50)
        self.assertAlmostEqual(compute_iou(box1, box3), 0.0)

    def test_majority_voting_commits_after_min_hits(self):
        tracker = MultiFramePlateTrackerVoting(min_hits=1)
        now = time.time()
        box = (100, 100, 80, 40)
        plate_str = "51F-999.99"

        # Frame 1: Valid plate with good confidence -> Commits with min_hits=1
        events1 = tracker.update([(box, plate_str, 0.9)], now=now)
        self.assertEqual(len(events1), 1)
        self.assertEqual(events1[0][1], plate_str)

        # Frame 2: Same vehicle still in frame -> Should NOT commit again (already committed)
        events2 = tracker.update([(box, plate_str, 0.95)], now=now + 0.1)
        self.assertEqual(len(events2), 0)

    def test_fast_track_registered_vehicle(self):
        tracker = MultiFramePlateTrackerVoting(min_hits=2)
        now = time.time()
        box = (200, 200, 80, 40)
        registered_plate = "63A-315.37"

        # Frame 1: High confidence read on registered car -> Commits immediately
        events = tracker.update([(box, registered_plate, 0.85)], now=now)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][1], registered_plate)

    def test_fuzzy_cooldown_suppresses_flicker(self):
        cooldown = PlateCooldownManager(cooldown_seconds=45.0)
        now = time.time()

        # Capture vehicle at time T
        cooldown.record_capture("63A-722.72", now=now)

        # 3 seconds later, OCR flickers '7' as '1' -> '63A-722.12'
        is_cool, remaining = cooldown.is_on_cooldown("63A-722.12", now=now + 3.0)
        self.assertTrue(is_cool, "Fuzzy cooldown must suppress 1-character OCR flicker within 25 seconds")
        self.assertGreater(remaining, 0.0)

        # A completely different vehicle arrives -> Should NOT be on cooldown
        is_cool_diff, _ = cooldown.is_on_cooldown("63C-123.45", now=now + 3.0)
        self.assertFalse(is_cool_diff, "Different vehicle must not be suppressed")

    def test_pipeline_tracking_direction_and_crop(self):
        import numpy as np
        tracker = MultiFramePlateTrackerVoting()
        dummy_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        now = time.time()

        # Frame 1: Detection box arrives
        box1 = ((100, 200, 80, 40), 0.9)
        ready_tracks1 = tracker.update_pipeline([box1], frame=dummy_frame, default_direction="IN", now=now)
        # Should have 1 track initialized with direction 'IN'
        self.assertEqual(len(tracker.tracks), 1)

        # Frame 2: Vehicle moves slightly
        box2 = ((105, 215, 85, 42), 0.92)
        ready_tracks2 = tracker.update_pipeline([box2], frame=dummy_frame, default_direction="IN", now=now + 0.1)
        self.assertGreaterEqual(len(ready_tracks2), 1)
        track = ready_tracks2[0]
        self.assertEqual(track.direction, "IN")
        self.assertTrue(track.direction_confirmed)
        self.assertIsNotNone(track.best_crop)
        self.assertFalse(track.ocr_done)

    def test_cross_camera_suppress_plate(self):
        tracker = MultiFramePlateTrackerVoting()
        now = time.time()
        box = (150, 150, 80, 40)
        tracker.update([(box, "63A-315.37", 0.9)], now=now)
        self.assertEqual(len(tracker.tracks), 1)

        # Suppress this plate (as caught by opposite camera)
        tracker.suppress_plate("63A-315.37")
        self.assertEqual(len(tracker.tracks), 0, "Active track on opposite camera must be purged")

if __name__ == "__main__":
    unittest.main()
