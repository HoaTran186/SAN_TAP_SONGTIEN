import unittest
from src.tracker.virtual_line import VirtualLine, line_intersect

class TestVirtualLine(unittest.TestCase):
    def test_line_intersect(self):
        # Two intersecting line segments
        A = (0.0, 50.0)
        B = (100.0, 50.0)
        C = (50.0, 0.0)
        D = (50.0, 100.0)
        self.assertTrue(line_intersect(A, B, C, D))

        # Two non-intersecting parallel segments
        E = (0.0, 20.0)
        F = (100.0, 20.0)
        self.assertFalse(line_intersect(A, B, E, F))

    def test_virtual_line_crossing_direction(self):
        # Horizontal gate line at y = 50% (normalized)
        gate_line = VirtualLine(name="TEST_GATE", p1=(0.0, 0.50), p2=(1.0, 0.50))
        frame_w, frame_h = 1000, 1000  # Gate is at y=500

        # Vehicle moves top to bottom (y: 400 -> 600) -> Should be 'IN'
        p_old_in = (500.0, 400.0)
        p_new_in = (500.0, 600.0)
        dir_in = gate_line.check_crossing(p_old_in, p_new_in, frame_w, frame_h)
        self.assertEqual(dir_in, "IN")

        # Vehicle moves bottom to top (y: 600 -> 400) -> Should be 'OUT'
        p_old_out = (500.0, 600.0)
        p_new_out = (500.0, 400.0)
        dir_out = gate_line.check_crossing(p_old_out, p_new_out, frame_w, frame_h)
        self.assertEqual(dir_out, "OUT")

        # Vehicle moves without crossing (y: 200 -> 300) -> Should be None
        p_old_none = (500.0, 200.0)
        p_new_none = (500.0, 300.0)
        dir_none = gate_line.check_crossing(p_old_none, p_new_none, frame_w, frame_h)
        self.assertIsNone(dir_none)

if __name__ == "__main__":
    unittest.main()
