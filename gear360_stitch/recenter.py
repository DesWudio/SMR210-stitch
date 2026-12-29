"""Re-center an equirectangular panorama by rotating the viewing sphere.

This is the equivalent of PTGui's "Set Center Point" / "Numerical Transform":
the panorama is rotated on the sphere so that a chosen point becomes the centre
of the equirectangular image. No content is changed -- only the direction from
which the sphere is unwrapped -- so the 360 viewing experience is identical;
only the initial viewing direction changes.

Direction convention (same as ``calibration.py``)::

    lon = 2*pi*(x/W - 0.5)
    lat = pi*(y/H - 0.5)          # +pi/2 at the BOTTOM row
    e   = [cos(lat)*cos(lon), cos(lat)*sin(lon), sin(lat)]

For an output pixel direction ``e_out``, the source direction sampled is
``e_src = e_out @ R``. Setting ``yaw`` / ``pitch`` therefore means "the point
currently at (yaw, pitch) degrees in the source becomes the new image centre".
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .metadata import build_exif, capture_datetime, save_panorama
from .projection import ConversionCancelled


class RecenterCancelled(RuntimeError):
    """Raised when a caller-supplied cancel event is set during rotation."""


def rotation_matrix(
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    roll_deg: float = 0.0,
) -> np.ndarray:
    """Build the 3x3 rotation that moves (yaw, pitch) to the image centre.

    ``yaw_deg`` is horizontal offset in degrees (positive = right of centre in
    the equirectangular image), ``pitch_deg`` is vertical offset (positive =
    below centre, matching the bottom-down latitude convention), and
    ``roll_deg`` tilts the horizon about the new centre (positive = clockwise
    rotation of the image content).
    """
    lon = np.deg2rad(yaw_deg)
    lat = np.deg2rad(pitch_deg)
    roll = np.deg2rad(roll_deg)

    cl, sl = np.cos(lat), np.sin(lat)
    co, so = np.cos(lon), np.sin(lon)

    # Row 0: the source direction that will appear at the output centre
    # (row-vector convention: (1, 0, 0) @ r == r[0]).
    row_x = np.array([cl * co, cl * so, sl], dtype=np.float64)
    # Row 2: the source direction corresponding to "down" in the output,
    # keeping the horizon level (no unintended roll).
    row_z = np.array([-sl * co, -sl * so, cl], dtype=np.float64)
    # Row 1: "right" in the output, completing a right-handed basis.
    row_y = np.cross(row_z, row_x)

    r = np.vstack((row_x, row_y, row_z))
    if roll != 0.0:
        cr, sr = np.cos(roll), np.sin(roll)
        r_roll = np.array(
            [[1.0, 0.0, 0.0], [0.0, cr, -sr], [0.0, sr, cr]],
            dtype=np.float64,
        )
        r = r_roll @ r
    return r


def rotate_panorama(
    pano: np.ndarray,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    roll_deg: float = 0.0,
    *,
    tile_rows: int = 256,
    interpolation: int = cv2.INTER_LINEAR,
    progress_callback=None,
    cancel_event=None,
) -> np.ndarray:
    """Rotate an equirectangular panorama on the sphere.

    Parameters
    ----------
    pano : (H, W, 3) BGR equirectangular image (2:1 aspect ratio).
    yaw_deg, pitch_deg, roll_deg : float
        See :func:`rotation_matrix`.
    tile_rows : int
        Rows per processing tile, to bound peak memory.
    interpolation : int
        OpenCV remap interpolation flag.
    progress_callback : callable, optional
        Called as ``callback(rows_done, total_rows)`` after each tile.
    cancel_event : threading.Event, optional
        Checked between tiles; setting it aborts with ``RecenterCancelled``.

    Returns
    -------
    (H, W, 3) uint8 BGR image of the same size as ``pano``.
    """
    if pano.ndim != 3 or pano.shape[2] != 3:
        raise ValueError("panorama must be a 3-channel BGR image")
    height, width = pano.shape[:2]
    r = rotation_matrix(yaw_deg, pitch_deg, roll_deg)
    out = np.empty_like(pano)

    for y0 in range(0, height, tile_rows):
        if cancel_event is not None and cancel_event.is_set():
            raise RecenterCancelled("recenter cancelled")
        y1 = min(y0 + tile_rows, height)
        xx = (np.arange(width, dtype=np.float64)[None, :] + 0.5) / width
        yy = (np.arange(y0, y1, dtype=np.float64)[:, None] + 0.5) / height
        lon = 2 * np.pi * (xx - 0.5)
        lat = np.pi * (yy - 0.5)
        cl = np.cos(lat)
        e = np.stack(
            [
                cl * np.cos(lon),
                cl * np.sin(lon),
                np.broadcast_to(np.sin(lat), (y1 - y0, width)),
            ],
            axis=-1,
        )
        es = e @ r
        lon_s = np.arctan2(es[..., 1], es[..., 0])
        lat_s = np.arcsin(np.clip(es[..., 2], -1.0, 1.0))

        map_x = ((lon_s / (2 * np.pi) + 0.5) * width - 0.5).astype(np.float32)
        map_y = ((lat_s / np.pi + 0.5) * height - 0.5).astype(np.float32)
        np.mod(map_x, width, out=map_x)  # horizontal 360-degree wrap
        np.clip(map_y, -0.5, height - 0.5, out=map_y)  # poles do not wrap

        out[y0:y1] = cv2.remap(
            pano,
            map_x,
            map_y,
            interpolation=interpolation,
            borderMode=cv2.BORDER_REPLICATE,
        )
        if progress_callback is not None:
            progress_callback(y1, height)

    return out


def process_file(
    src: Path,
    dst: Path,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    roll_deg: float = 0.0,
    *,
    quality: int = 95,
    copy_exif: bool = True,
    write_xmp: bool = True,
    tile_rows: int = 256,
    progress_callback=None,
    cancel_event=None,
) -> None:
    """Load an equirectangular JPEG, rotate it, and save with metadata."""
    pano = cv2.imread(str(src), cv2.IMREAD_COLOR)
    if pano is None:
        raise ValueError(f"cannot read panorama: {src}")
    result = rotate_panorama(
        pano,
        yaw_deg,
        pitch_deg,
        roll_deg,
        tile_rows=tile_rows,
        progress_callback=progress_callback,
        cancel_event=cancel_event,
    )
    exif = build_exif(src, result.shape[1], result.shape[0]) if copy_exif else None
    date_created, mtime = capture_datetime(src) if copy_exif else (None, None)
    save_panorama(
        result,
        dst,
        quality=quality,
        exif=exif,
        xmp=write_xmp,
        date_created=date_created,
        mtime=mtime,
    )
