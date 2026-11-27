#!/usr/bin/env python3
"""CLI entry point: convert dual-fisheye photos to equirectangular panoramas."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gear360_stitch.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
