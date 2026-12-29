#!/usr/bin/env python3
"""Standalone entry point for the panorama re-centering window."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gear360_stitch.recenter_gui import main

if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
