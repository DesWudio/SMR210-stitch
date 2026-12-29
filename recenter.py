"""Command-line entry point for re-centering an equirectangular panorama."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from gear360_stitch.recenter import process_file


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="recenter.py",
        description=(
            "Rotate an equirectangular panorama on the sphere (PTGui-style "
            "Set Center Point / Numerical Transform). Content is unchanged; "
            "only the centre of the unwrapped image changes."
        ),
    )
    parser.add_argument("input", help="equirectangular panorama image")
    parser.add_argument("-o", "--output", help="output file (default: <name>_centered.JPG)")
    parser.add_argument(
        "--yaw", type=float, default=0.0,
        help="horizontal centre offset in degrees, -180..180 (positive = right)",
    )
    parser.add_argument(
        "--pitch", type=float, default=0.0,
        help="vertical centre offset in degrees, -90..90 (positive = down)",
    )
    parser.add_argument(
        "--roll", type=float, default=0.0,
        help="horizon tilt in degrees, -45..45 (positive = clockwise)",
    )
    parser.add_argument("--quality", type=int, default=95, help="JPEG quality (default: 95)")
    parser.add_argument("--no-exif", action="store_true", help="do not copy EXIF")
    parser.add_argument("--no-xmp", action="store_true", help="do not write GPano XMP")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    src = Path(args.input)
    if not src.is_file():
        print(f"Input not found: {src}", file=sys.stderr)
        return 2
    dst = Path(args.output) if args.output else src.with_name(f"{src.stem}_centered.JPG")
    start = time.time()
    try:
        process_file(
            src,
            dst,
            args.yaw,
            args.pitch,
            args.roll,
            quality=args.quality,
            copy_exif=not args.no_exif,
            write_xmp=not args.no_xmp,
        )
    except Exception as exc:
        print(f"FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"{src} -> {dst} ({time.time() - start:.1f}s)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
