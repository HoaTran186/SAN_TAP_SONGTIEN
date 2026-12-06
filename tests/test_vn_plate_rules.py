import unittest
from src.vision.vn_plate_rules import vn_plate_rules

class TestVNPlateRules(unittest.TestCase):
    def test_noise_rejection(self):
        self.assertIsNone(vn_plate_rules.process(["TAP LAI"]))
        self.assertIsNone(vn_plate_rules.process(["TAP LAIL"]))
        self.assertIsNone(vn_plate_rules.process(["TAPLAIL"]))
        self.assertIsNone(vn_plate_rules.process(["IPC"]))
        self.assertIsNone(vn_plate_rules.process(["TRUONG", "SONG", "TIEN"]))
        self.assertIsNone(vn_plate_rules.process(["ISUZU"]))

    def test_single_line_plate(self):
        self.assertEqual(vn_plate_rules.process(["63A-128.99"]), "63A-128.99")
        self.assertEqual(vn_plate_rules.process(["63A44773"]), "63A-447.73")
        # 4-digit truncated reads (like 63A-7211 from 63A-721.41) must be rejected
        self.assertIsNone(vn_plate_rules.process(["63A-7211"]))
        self.assertIsNone(vn_plate_rules.process(["63B-1234"]))

    def test_two_line_plate(self):
        # Line 1: '63A', Line 2: '31537'
        p1 = vn_plate_rules.process(["63A", "31537"])
        self.assertEqual(p1, "63A-315.37")

        # Two-line with noise tokens around it
        p2 = vn_plate_rules.process(["TAP LAI", "63A", "31537", "IPC"])
        self.assertEqual(p2, "63A-315.37")

    def test_positional_character_correction(self):
        # 'G3A' -> '63A' (Tiền Giang province code)
        p = vn_plate_rules.process(["G3A", "44773"])
        self.assertEqual(p, "63A-447.73")

        # Numbers misread as letters in digits section ('4477B' -> '447.78')
        fixed = vn_plate_rules.correct_characters_by_position("63A4477B")
        self.assertEqual(fixed, "63A44778")

    def test_whitelist_snapping(self):
        # Slight edit distance match snaps to registered vehicle
        matched = vn_plate_rules.match_whitelist("63A-315.38")  # dist=1 to 63A-315.37
        self.assertEqual(matched, "63A-315.37")

    def test_motorcycle_rejection(self):
        # Two-line motorcycle plates must be strictly rejected
        self.assertIsNone(vn_plate_rules.process(["63-B1", "123.45"]))
        self.assertIsNone(vn_plate_rules.process(["63-B2", "345.67"]))
        self.assertIsNone(vn_plate_rules.process(["63-K1", "999.99"]))
        self.assertIsNone(vn_plate_rules.process(["59-P1", "123.45"]))
        # Single-line concatenated motorcycle plate
        self.assertIsNone(vn_plate_rules.process(["63B112345"]))
        self.assertIsNone(vn_plate_rules.process(["59P199999"]))
        # Electric / 50cc two-wheelers
        self.assertIsNone(vn_plate_rules.process(["63AA", "123.45"]))
        self.assertIsNone(vn_plate_rules.process(["63AA12345"]))
        # Honda Wave 50cc / electric 63-AD 139.50
        self.assertIsNone(vn_plate_rules.process(["63-AD", "139.50"]))
        self.assertIsNone(vn_plate_rules.process(["63AD13950"]))
        self.assertIsNone(vn_plate_rules.process(["63", "B1", "13950"]))
        self.assertIsNone(vn_plate_rules.process(["B1", "13950"]))
        self.assertIsNone(vn_plate_rules.process(["AD", "13950"]))

    def test_automobile_acceptance(self):
        # Civil cars (A), buses (B), trucks (C), vans (D), joint-venture (LD)
        self.assertEqual(vn_plate_rules.parse_and_format(["63A", "31537"]), "63A-315.37")
        self.assertEqual(vn_plate_rules.parse_and_format(["63B", "12899"]), "63B-128.99")
        self.assertEqual(vn_plate_rules.parse_and_format(["63C", "12345"]), "63C-123.45")
        self.assertEqual(vn_plate_rules.parse_and_format(["63D", "00123"]), "63D-001.23")
        self.assertEqual(vn_plate_rules.parse_and_format(["63LD", "00123"]), "63LD-001.23")
        # Direct single line cars
        self.assertEqual(vn_plate_rules.parse_and_format(["63A-128.99"]), "63A-128.99")
        self.assertEqual(vn_plate_rules.parse_and_format(["63LD-001.23"]), "63LD-001.23")

    def test_strict_vietnamese_car_plate_validation(self):
        # Valid automobile plates
        self.assertTrue(vn_plate_rules.is_valid_vietnamese_car_plate("63A-315.37"))
        self.assertTrue(vn_plate_rules.is_valid_vietnamese_car_plate("63A-128.99"))
        self.assertTrue(vn_plate_rules.is_valid_vietnamese_car_plate("63C-123.45"))
        self.assertTrue(vn_plate_rules.is_valid_vietnamese_car_plate("51F-999.99"))
        self.assertTrue(vn_plate_rules.is_valid_vietnamese_car_plate("63LD-001.23"))

        # Invalid formats / 4-digit truncated / motorcycles / non-plates
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("63A-7211"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("63A-1234"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("63B1-139.50"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("63AD-139.50"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("63A"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("315.37"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("05A-123.45"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate("TAP LAI"))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate(""))
        self.assertFalse(vn_plate_rules.is_valid_vietnamese_car_plate(None))

if __name__ == "__main__":
    unittest.main()
