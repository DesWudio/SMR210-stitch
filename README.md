# Gear 360 Dual-Fisheye → Equirectangular Converter

[English](README.md) | 中文

A Python tool for the Samsung **SM-R210 (Gear 360, 2017)**. It converts the
`5792×2896` dual-fisheye photos copied straight from the memory card into
`5760×2880` equirectangular panoramas that VR players, Google Street View and
YouTube 360 can recognize.

## Installation

```bash
python3 -m pip install --target .deps -r requirements.txt
```

Dependencies are installed into `.deps/` (ignored by Git, not committed);
`run.sh`, `run_gui.sh` and `run_recenter.sh` add it to `PYTHONPATH` automatically.
You can also create a virtual environment and run `stitch.py` / `gui.py` directly.

## Graphical interface (recommended)

```bash
./run_gui.sh
```

The interface follows a conventional converter layout: add single images or a
whole folder in the input list, choose an output directory, pick a size preset
(Native / 4K / 2K / 1K or enter custom dimensions) and JPEG quality, then click
**Start**. Conversion runs in a background thread with a live progress bar and
log, and can be cancelled at any time. Output files are named
`<original>_eq.JPG`, with the source EXIF preserved (including the original
capture date/time, also written to XMP `photoshop:DateCreated` and the file's
modification timestamp) and GPano tags written.

The GUI requires tkinter (`run_gui.sh` uses the system `python3`, which must
include tkinter); the command-line tool does not. Both share the same
dependencies in `.deps/`. Use the language menu in the top-right corner of the
window to switch between English and Chinese.

## Command line

```bash
# Single image
./run.sh Input/photo.JPG -o output/photo_eq.JPG

# Convert a whole directory (default: write *_eq.JPG next to each input)
./run.sh Input/ --outdir output

# Custom output size and blend width
./run.sh Input/photo.JPG -o output/pano.jpg --width 4096 --height 2048 --blend 8
```

Or create a virtual environment yourself:

```bash
python3 -m venv .venv-new
.venv-new/bin/pip install -r requirements.txt
.venv-new/bin/python stitch.py Input/photo.JPG -o output/pano.jpg
```

> Dependencies live in `.deps/`; `run.sh` / `run_gui.sh` add it to `PYTHONPATH`.

### Common options

| Option | Description |
|---|---|
| `-o FILE` | Output file for a single input |
| `--outdir DIR` | Output directory for batch mode |
| `--width / --height` | Output size (default `5760×2880`, scaled with the input) |
| `--blend DEG` | Soft seam width in the overlap, default `8°`; `0` for a hard seam |
| `--theta-max DEG` | Maximum fisheye incidence angle, default `98.2°` |
| `--quality N` | JPEG quality, default 95 |
| `--tile-rows N` | Rows per processing tile; lower it to reduce memory use |
| `--no-exif / --no-xmp` | Skip copying EXIF / writing GPano XMP tags |
| `-q` | Quiet mode |

## Re-centering an existing panorama (PTGui-style)

Sometimes the camera was not pointing directly at the subject, so the subject
ends up off-centre in the equirectangular image. This is a **separate tool**:
after converting your dual-fisheye photos, open it whenever you want to move the
subject to the centre of the panorama. It is equivalent to PTGui's
**Set Center Point** / **Numerical Transform** — a pure rotation of the viewing
sphere, so the 360 viewing experience is unchanged, only the image's unwrap
direction (and initial viewing direction) changes.

```bash
./run_recenter.sh                       # open the standalone window
./run_recenter.sh output/photo_eq.JPG   # open with an image loaded
```

In the window, click the subject in the left preview to make it the new centre,
or enter **Yaw / Pitch / Roll** numerically (Yaw = horizontal centre offset,
Pitch = vertical centre offset, Roll = horizon level). The right preview updates
live; **Save result…** writes the full-resolution panorama with the original
EXIF (including capture time) and GPano tags preserved. The same button is also available in the converter's main
window (**Re-center panorama…**).

Command line:

```bash
./run_recenter.sh --cli output/photo_eq.JPG --yaw 30 --pitch -5 -o output/photo_centered.JPG
```

## Geometry and SM-R210 parameters

Conversion uses **inverse mapping**: for each output pixel we compute the
spherical direction, project it into both fisheye lenses, and blend the overlap.
This avoids holes and keeps sub-pixel geometric accuracy.

| Parameter | Value (native 5792×2896) |
|---|---|
| Projection | Equidistant fisheye (theta), `r = f·θ` |
| Left lens center | `(1447.56, 1449.11)` |
| Right lens center | `(4343.25, 1449.30)` |
| Focal length | `f = 851.08 / 850.67 px/rad` |
| Lens field of view | about `196°` (`θ_max = 98.2°`) |
| Lens rotations | fitted 3×3 matrices (roughly 90° about X/Y) |
| Default output | `5760×2880` (same as the camera app) |

These parameters were not looked up — they were fitted against **8 pairs of raw
images plus the camera app's own `_eq.JPG` outputs** using SIFT correspondences
and robust least squares:

- 5654 valid matches (5318 after rejecting 6% outliers);
- median angular residual **0.05°**, p90 **0.16°**;
- both lens centers and focal lengths were fitted to remove assembly error.

The overlap seam width was also scanned: an `8°` soft seam best matches the
camera's own output; `0°` (hard seam) works but leaves slight jumps at the edge.
Resampling is bilinear, and JPEG output copies the source EXIF (camera model,
exposure, time, etc.) and writes Google GPano XMP tags.

## Validation

```bash
# Compare against reference images (place them in Input/eq/)
PYTHONPATH=.deps python3 validate.py

# GUI startup self-test (does not enter the main loop)
./run_gui.sh --self-test
```

Results measured on the original 8 samples during development:

| Metric | Range |
|---|---|
| MAE (0–255) | 1.26 – 2.88, average **1.92** |
| RMSE | 2.66 – 5.96 |
| PSNR | **32.6 – 39.6 dB** |

The remaining difference is mostly JPEG recompression and resampling; geometric
error is negligible.

## Project structure

```
gui.py                     GUI entry point
run_gui.sh                 GUI launcher (with local dependencies)
stitch.py                  CLI entry point
run.sh                     CLI launcher (with local dependencies)
run_recenter.sh            standalone re-center tool launcher (GUI or --cli)
recenter.py                re-center CLI entry point
recenter_gui.py            standalone re-center GUI entry point
validate.py                quality check against camera-generated references
gear360_stitch/
  calibration.py           SM-R210 calibration and scaling
  projection.py            inverse mapping, tiled resampling, overlap blending
  metadata.py              EXIF copy and GPano XMP writing
  cli.py                   argument parsing and batch processing
  gui.py                   desktop UI, worker thread, progress/cancel
  recenter.py              spherical rotation of equirectangular panoramas
  recenter_gui.py          standalone re-center window (bilingual)
Input/                     input directory (empty; add your own images)
Input/eq/                  optional reference directory for validate.py
```

## Notes

- Calibrated for **SM-R210 / 5792×2896**. Scaled inputs are handled by scaling
  the parameters by width; other models (e.g. SM-C200 / 7776×3888) need a new
  calibration and cannot reuse these parameters.
- Output orientation matches the camera. To change the viewing centre afterwards,
  use the standalone re-center tool described above (a plain 2D image rotation
  will *not* do this correctly).
- Tiled processing keeps peak memory in the hundreds of MB; use
  `--tile-rows 128` to lower it further.
