"""Command line interface for gear360-stitch."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import cv2

from .calibration import MODEL_PRESETS, preset_for
from .metadata import build_exif, capture_datetime, save_panorama
from .projection import convert

IMAGE_EXTENSIONS = ("*.JPG", "*.jpg", "*.JPEG", "*.jpeg", "*.PNG", "*.png")


def _detect_model(path: Path) -> str | None:
    try:
        import piexif

        exif = piexif.load(str(path))
        raw = exif.get("0th", {}).get(piexif.ImageIFD.Model)
        if raw:
            return raw.decode("ascii", errors="ignore").rstrip("\x00")
    except Exception:
        pass
    return None


def collect_inputs(inputs: list[str]) -> list[Path]:
    paths: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            for ext in IMAGE_EXTENSIONS:
                paths.extend(sorted(p.glob(ext)))
        elif p.is_file():
            paths.append(p)
        else:
            matches = sorted(Path().glob(item))
            paths.extend(matches)
    # de-duplicate while preserving order
    seen: set[str] = set()
    unique = []
    for p in paths:
        key = str(p.resolve())
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="stitch.py",
        description=(
            "Convert Samsung Gear 360 SM-R210 dual-fisheye photos into "
            "equirectangular 360 panoramas."
        ),
    )
    parser.add_argument("inputs", nargs="+", help="input image(s), directory, or glob")
    parser.add_argument("-o", "--output", help="output file (single input only)")
    parser.add_argument("--outdir", help="output directory (default: beside each input)")
    parser.add_argument(
        "--preset",
        default="sm-r210",
        help="camera calibration preset (default: sm-r210; auto-detected from EXIF)",
    )
    parser.add_argument("--width", type=int, help="output width (default: 5760 scaled)")
    parser.add_argument("--height", type=int, help="output height (default: 2880 scaled)")
    parser.add_argument(
        "--blend",
        type=float,
        default=None,
        help="soft seam width in degrees; 0 = hard seam (default: 8)",
    )
    parser.add_argument(
        "--theta-max", type=float, default=None, help="maximum lens ray angle in degrees"
    )
    parser.add_argument("--quality", type=int, default=95, help="JPEG quality (default: 95)")
    parser.add_argument("--tile-rows", type=int, default=256, help="rows per tile")
    parser.add_argument("--no-exif", action="store_true", help="do not copy EXIF")
    parser.add_argument("--no-xmp", action="store_true", help="do not write GPano XMP")
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress progress")
    return parser


def process(
    input_path: Path,
    output_path: Path,
    *,
    preset: str = "sm-r210",
    width: int | None = None,
    height: int | None = None,
    blend: float | None = None,
    theta_max: float | None = None,
    quality: int = 95,
    tile_rows: int = 256,
    copy_exif: bool = True,
    write_xmp: bool = True,
) -> None:
    raw = cv2.imread(str(input_path), cv2.IMREAD_COLOR)
    if raw is None:
        raise ValueError(f"cannot read image: {input_path}")

    model = _detect_model(input_path)
    key = preset
    if model:
        if model in MODEL_PRESETS:
            key = MODEL_PRESETS[model]
        else:
            print(
                f"Warning: no calibration for camera model {model!r}; using {key!r}.",
                file=sys.stderr,
            )
    calib = preset_for(key).scaled_to(raw.shape[1], raw.shape[0])

    panorama = convert(
        raw,
        calib,
        width=width,
        height=height,
        blend_width_deg=blend,
        theta_max_deg=theta_max,
        tile_rows=tile_rows,
    )
    exif = build_exif(input_path, panorama.shape[1], panorama.shape[0]) if copy_exif else None
    date_created, mtime = capture_datetime(input_path) if copy_exif else (None, None)
    save_panorama(
        panorama,
        output_path,
        quality=quality,
        exif=exif,
        xmp=write_xmp,
        date_created=date_created,
        mtime=mtime,
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = collect_inputs(args.inputs)
    if not paths:
        print("No input images found.", file=sys.stderr)
        return 2
    if args.output and len(paths) > 1:
        print("-o/--output can only be used with a single input image.", file=sys.stderr)
        return 2

    for path in paths:
        if args.output:
            out = Path(args.output)
        else:
            name = f"{path.stem}_eq.JPG"
            out = Path(args.outdir) / name if args.outdir else path.with_name(name)
        start = time.time()
        try:
            process(
                path,
                out,
                preset=args.preset,
                width=args.width,
                height=args.height,
                blend=args.blend,
                theta_max=args.theta_max,
                quality=args.quality,
                tile_rows=args.tile_rows,
                copy_exif=not args.no_exif,
                write_xmp=not args.no_xmp,
            )
        except Exception as exc:
            print(f"FAILED {path}: {exc}", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"{path} -> {out} ({time.time() - start:.1f}s)")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
