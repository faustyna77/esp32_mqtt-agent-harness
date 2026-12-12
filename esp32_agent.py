"""Run the terminal harness from a downloaded project directory."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "agent"))
from main import main

if __name__ == "__main__":
    main()
