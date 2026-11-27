"""Dual-fisheye -> equirectangular inverse mapping.

The conversion is an inverse warp: for every output pixel we compute a viewing
direction, project that direction into each fisheye lens, and sample the raw
image. This avoids holes and preserves sub-pixel geometry, unlike forward
splatting. The two lenses are combined in their overlap region with a soft
seam centred where both lenses are equally oblique.
"""

from __future__ import annotations

import numpy as np
import cv2

from .calibration import NATIVE_WIDTH, Calibration

NATIVE_OUTPUT_WIDTH = 5760
NATIVE_OUTPUT_HEIGHT = 2880


class ConversionCancelled(RuntimeError):
    """Raised when a caller-supplied cancel event is set during conversion."""


def directional_map(
    directions: np.ndarray,
    calibration: Calibration,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Project unit viewing directions into both fisheye lenses.

    Parameters
    ----------
    directions : (N, 3) array
        Unit vectors in the equirectangular frame (see ``calibration.py``).
    calibration : Calibration

    Returns
    -------
    pixels : (2, N, 2) array
        Sample coordinates ``(x, y)`` in the raw image for each lens.
    theta : (2, N) array
        Ray angle from each lens axis, in radians.
    valid : (2, N) bool array
        Whether the direction falls inside the lens's circular image.
    """
    e = np.asarray(directions, dtype=np.float64)
    n_lenses = len(calibration.centers)
    pixels = np.empty((n_lenses, len(e), 2), dtype=np.float64)
    theta = np.empty((n_lenses, len(e)), dtype=np.float64)
    valid = np.empty((n_lenses, len(e)), dtype=bool)

    for i, ((cx, cy), f, rot) in enumerate(
        zip(calibration.centers, calibration.focal, calibration.rotations)
    ):
        l = e @ rot  # row-vector convention
        lz = np.clip(l[:, 2], -1.0, 1.0)
        th = np.arccos(lz)
        ph = np.arctan2(l[:, 1], l[:, 0])
        pixels[i, :, 0] = cx + f * th * np.cos(ph)
        pixels[i, :, 1] = cy + f * th * np.sin(ph)
        theta[i] = th
        valid[i] = th <= calibration.theta_max
    return pixels, theta, valid


def equirectangular_directions(width: int, height: int) -> np.ndarray:
    """Unit directions for every pixel centre of a W x H equirectangular image."""
    y, x = np.mgrid[0:height, 0:width].astype(np.float64)
    lon = 2 * np.pi * ((x + 0.5) / width - 0.5)
    lat = np.pi * ((y + 0.5) / height - 0.5)
    return np.stack(
        [np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)],
        axis=-1,
    )


def convert(
    raw: np.ndarray,
    calibration: Calibration,
    width: int | None = None,
    height: int | None = None,
    blend_width_deg: float | None = None,
    theta_max_deg: float | None = None,
    tile_rows: int = 256,
    interpolation: int = cv2.INTER_LINEAR,
    progress_callback=None,
    cancel_event=None,
) -> np.ndarray:
    """Convert a dual-fisheye image to an equirectangular panorama.

    Parameters
    ----------
    raw : (H, W, 3) BGR image
        Raw image copied from the camera SD card.
    calibration : Calibration
        Lens geometry, normally ``SM_R210`` scaled to ``raw``.
    width, height : int, optional
        Output size. Defaults to 5760x2880 scaled with the input.
    blend_width_deg : float, optional
        Total angular width of the soft seam, in degrees. ``0`` gives a hard
        seam at equal ray angles. Default: 8 degrees (matches Samsung output).
    theta_max_deg : float, optional
        Override the outermost usable ray angle of the circular images.
    tile_rows : int
        Rows per processing tile; lower this to reduce peak memory use.
    interpolation : int
        OpenCV remap interpolation flag.
    progress_callback : callable, optional
        Called as ``callback(rows_done, total_rows)`` after each tile.
    cancel_event : threading.Event, optional
        Checked between tiles; setting it aborts with ``ConversionCancelled``.

    Returns
    -------
    (height, width, 3) uint8 BGR image.
    """
    if raw.ndim != 3 or raw.shape[2] != 3:
        raise ValueError("raw image must be a 3-channel BGR image")

    # Scale the default output with the *native* input size, not with the
    # possibly already-rescaled calibration object.
    scale = raw.shape[1] / NATIVE_WIDTH
    if width is None:
        width = round(NATIVE_OUTPUT_WIDTH * scale)
    if height is None:
        height = round(NATIVE_OUTPUT_HEIGHT * scale)
    if width <= 0 or height <= 0:
        raise ValueError("output dimensions must be positive")

    blend = calibration.blend_width_deg if blend_width_deg is None else blend_width_deg
    theta_max = np.deg2rad(
        calibration.theta_max_deg if theta_max_deg is None else theta_max_deg
    )

    out = np.zeros((height, width, 3), dtype=np.uint8)
    for y0 in range(0, height, tile_rows):
        if cancel_event is not None and cancel_event.is_set():
            raise ConversionCancelled("conversion cancelled")
        y1 = min(y0 + tile_rows, height)
        xx = (np.arange(width, dtype=np.float32)[None, :] + 0.5) / width
        yy = (np.arange(y0, y1, dtype=np.float32)[:, None] + 0.5) / height
        lon = 2 * np.pi * (xx - 0.5)
        lat = np.pi * (yy - 0.5)
        cl = np.cos(lat)
        e = (
            cl * np.cos(lon),
            cl * np.sin(lon),
            np.broadcast_to(np.sin(lat), (y1 - y0, width)),
        )

        warped_images = []
        thetas = []
        valids = []
        for (cx, cy), f, rot in zip(
            calibration.centers, calibration.focal, calibration.rotations
        ):
            # row-vector convention: l = e @ rot
            lx = e[0] * rot[0, 0] + e[1] * rot[1, 0] + e[2] * rot[2, 0]
            ly = e[0] * rot[0, 1] + e[1] * rot[1, 1] + e[2] * rot[2, 1]
            lz = e[0] * rot[0, 2] + e[1] * rot[1, 2] + e[2] * rot[2, 2]
            th = np.arccos(np.clip(lz, -1.0, 1.0))
            ph = np.arctan2(ly, lx)
            r = f * th
            map_x = (cx + r * np.cos(ph)).astype(np.float32)
            map_y = (cy + r * np.sin(ph)).astype(np.float32)
            warped_images.append(
                cv2.remap(
                    raw,
                    map_x,
                    map_y,
                    interpolation=interpolation,
                    borderMode=cv2.BORDER_CONSTANT,
                    borderValue=(0, 0, 0),
                ).astype(np.float32)
            )
            thetas.append(th)
            valids.append(th <= theta_max)

        th0, th1 = thetas[0], thetas[1]
        valid0, valid1 = valids[0], valids[1]
        if blend <= 0:
            w0 = (valid0 & ((th0 <= th1) | ~valid1)).astype(np.float32)
            w1 = (valid1 & ((th1 < th0) | ~valid0)).astype(np.float32)
        else:
            bw = np.deg2rad(blend)
            w0 = np.clip(0.5 + (th1 - th0) / (2 * bw), 0.0, 1.0) * valid0
            w1 = np.clip(0.5 + (th0 - th1) / (2 * bw), 0.0, 1.0) * valid1

        accum = warped_images[0] * w0[..., None] + warped_images[1] * w1[..., None]
        weight_sum = w0 + w1
        np.divide(
            accum,
            np.maximum(weight_sum[..., None], 1e-6),
            out=accum,
            where=weight_sum[..., None] > 1e-6,
        )
        accum[weight_sum <= 1e-6] = 0
        out[y0:y1] = np.clip(accum, 0, 255).astype(np.uint8)
        if progress_callback is not None:
            progress_callback(y1, height)

    return out
