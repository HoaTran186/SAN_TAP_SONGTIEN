import os
import sys
import unittest

os.environ["YOLO_CONFIG_DIR"] = "D:/SAN_TAP_SONGTIEN/models"

if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.discover(start_dir="tests", pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)

