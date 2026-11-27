#!/usr/bin/env python3
"""Validate conversion quality against camera-generated equirectangular images."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gear360_stitch.projection import convert
from gear360_stitch.calibration import SM_R210


def compare(raw_path: Path, ref_path: Path, blend: float) -> dict[str, float]:
    raw = cv2.imread(str(raw_path), cv2.IMREAD_COLOR)
    ref = cv2.imread(str(ref_path), cv2.IMREAD_COLOR)
    if raw is None or ref is None:
        raise ValueError(f"cannot read {raw_path} or {ref_path}")
    calib = SM_R210.scaled_to(raw.shape[1], raw.shape[0])
    out = convert(raw, calib, width=ref.shape[1], height=ref.shape[0], blend_width_deg=blend)
    diff = cv2.absdiff(out, ref).astype(np.float64)
    mse = float((diff**2).mean())
    return {
        "mae": float(diff.mean()),
        "rmse": float(np.sqrt(mse)),
        "psnr": float(10 * np.log10(255.0**2 / mse)) if mse > 0 else float("inf"),
        "p99": float(np.percentile(diff, 99)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", default="Input", help="directory of raw images")
    parser.add_argument("--reference-dir", default="Input/eq", help="directory of reference images")
    parser.add_argument("--blend", type=float, default=8.0, help="seam width in degrees")
    parser.add_argument("--max-mae", type=float, default=5.0, help="fail if any MAE exceeds this")
    args = parser.parse_args(argv)

    raw_dir = Path(args.input_dir)
    ref_dir = Path(args.reference_dir)
    pairs = []
    for raw in sorted(raw_dir.glob("360_*.JPG")):
        ref = ref_dir / f"{raw.stem}_eq.JPG"
        if ref.exists():
            pairs.append((raw, ref))
    if not pairs:
        print("No raw/reference pairs found.", file=sys.stderr)
        return 2

    print(f"Validating {len(pairs)} image pairs (blend={args.blend} deg)")
    print(f"{'image':<16} {'MAE':>8} {'RMSE':>8} {'PSNR':>8} {'p99':>8}")
    results = []
    for raw, ref in pairs:
        stats = compare(raw, ref, args.blend)
        results.append(stats)
        print(
            f"{raw.name:<16} {stats['mae']:8.3f} {stats['rmse']:8.3f} "
            f"{stats['psnr']:8.2f} {stats['p99']:8.1f}"
        )
    worst = max(r["mae"] for r in results)
    avg = float(np.mean([r["mae"] for r in results]))
    print(f"{'AVERAGE':<16} {avg:8.3f}")
    print(f"Worst MAE: {worst:.3f} (threshold {args.max_mae:.1f})")
    return 0 if worst <= args.max_mae else 1


if __name__ == "__main__":
    raise SystemExit(main())
