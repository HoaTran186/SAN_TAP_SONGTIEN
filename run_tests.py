import os
import sys
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
os.environ["YOLO_CONFIG_DIR"] = str(BASE_DIR / "models")
import unittest
import warnings

# Suppress benign PyTorch pin_memory warnings
warnings.filterwarnings("ignore", message=".*pin_memory.*")
warnings.filterwarnings("ignore", category=UserWarning, module="torch")
os.environ["PYTHONWARNINGS"] = "ignore"

def main():
    loader = unittest.TestLoader()
    suite = loader.discover("tests", pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)

if __name__ == "__main__":
    main()
