"""Calibrated geometry for the Samsung Gear 360 SM-R210 (2017).

The numbers below were fitted directly against eight pairs of camera-generated
raw/equirectangular sample images using SIFT correspondences and a robust
least-squares rotation solver (median angular residual 0.05 deg).

Projection model
----------------
Each lens is an *equidistant* (theta) fisheye: the radial distance from the
lens centre in the raw image is proportional to the ray angle theta.

    l = [sin(theta)*cos(phi), sin(theta)*sin(phi), cos(theta)]
    e = l @ R                       (row-vector convention)

where ``e`` is the unit viewing direction expressed in the equirectangular
frame used by this package::

    lon = 2*pi*(x/W - 0.5)
    lat = pi*(y/H - 0.5)            # note: +pi/2 at the BOTTOM row

The sign convention reproduces the camera's own output orientation exactly;
it differs by a 180-degree rotation about X from the usual "north up" physics
convention, which is simply a different choice of world axes.

All constants are expressed for the native 5792x2896 dual-fisheye frame and
scale linearly with the input image width.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
import numpy as np

NATIVE_WIDTH = 5792
NATIVE_HEIGHT = 2896

# Lens centres, in native raw-image pixel coordinates (x, y).
NATIVE_CENTERS = (
    (1447.5636, 1449.1141),   # left lens
    (4343.2483, 1449.3017),   # right lens
)

# Fisheye focal length in pixels per radian (equidistant mapping).
NATIVE_FOCAL = (851.0833, 850.6682)

# Rotation from each lens-local frame to the equirectangular frame.
NATIVE_ROTATIONS = (
    np.array([
        [1.00562661e-03, -8.80435607e-04, 9.99999107e-01],
        [-9.99999494e-01, 2.24242035e-06, 1.00562897e-03],
        [-3.12780990e-06, -9.99999612e-01, -8.80432907e-04],
    ], dtype=np.float64),
    np.array([
        [-1.35973986e-03, 1.04830571e-03, -9.99998526e-01],
        [9.99999075e-01, 3.16930328e-05, -1.35970738e-03],
        [3.02675971e-05, -9.99999450e-01, -1.04834784e-03],
    ], dtype=np.float64),
)

# Each circular image covers about 195 degrees; 98.2 deg is the measured rim.
THETA_MAX_DEG = 98.2

# Width (in degrees of theta difference) of the soft seam. 8 degrees gives the
# closest match to Samsung's own stitching; 0 selects a hard seam.
BLEND_WIDTH_DEG = 8.0


@dataclass(frozen=True)
class Calibration:
    """Geometry of one dual-fisheye camera, in raw-image pixel units."""

    name: str
    width: int
    height: int
    centers: tuple[tuple[float, float], tuple[float, float]]
    focal: tuple[float, float]
    rotations: tuple[np.ndarray, np.ndarray]
    theta_max_deg: float = THETA_MAX_DEG
    blend_width_deg: float = BLEND_WIDTH_DEG

    def scaled_to(self, width: int, height: int | None = None) -> "Calibration":
        """Return a copy scaled for a resized raw image.

        The dual-fisheye format is 2:1; if only ``width`` is supplied, height
        is derived from the native aspect ratio.
        """
        if height is None:
            height = round(width * NATIVE_HEIGHT / NATIVE_WIDTH)
        sx = width / self.width
        sy = height / self.height
        return replace(
            self,
            width=width,
            height=height,
            centers=tuple((cx * sx, cy * sy) for cx, cy in self.centers),  # type: ignore[arg-type]
            focal=tuple(f * sx for f in self.focal),  # type: ignore[arg-type]
        )

    @property
    def theta_max(self) -> float:
        return np.deg2rad(self.theta_max_deg)


SM_R210 = Calibration(
    name="SM-R210 (Gear 360 2017)",
    width=NATIVE_WIDTH,
    height=NATIVE_HEIGHT,
    centers=NATIVE_CENTERS,
    focal=NATIVE_FOCAL,
    rotations=NATIVE_ROTATIONS,
)

PRESETS = {"sm-r210": SM_R210}

# Model names as they appear in EXIF.
MODEL_PRESETS = {
    "SM-R210": "sm-r210",
}


def preset_for(name: str | None) -> Calibration:
    """Look up a calibration by preset name or EXIF model string."""
    if not name:
        return SM_R210
    key = name.strip().lower()
    if key in PRESETS:
        return PRESETS[key]
    if name.strip().upper() in MODEL_PRESETS:
        return PRESETS[MODEL_PRESETS[name.strip().upper()]]
    raise ValueError(f"Unknown camera preset: {name!r}. Available: {', '.join(PRESETS)}")
