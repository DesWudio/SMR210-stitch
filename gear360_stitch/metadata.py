"""Preserve camera metadata and tag the result as an equirectangular panorama."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import cv2
from PIL import Image

try:
    import piexif
except ImportError:  # pragma: no cover - piexif is a declared dependency
    piexif = None


GPANO_XMP = """<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
   xmlns:GPano="http://ns.google.com/photos/1.0/panorama/"
   GPano:UsePanoramaViewer="True"
   GPano:ProjectionType="equirectangular"
   GPano:PoseHeadingDegrees="0.0"
   GPano:PosePitchDegrees="0.0"
   GPano:PoseRollDegrees="0.0"
   GPano:CroppedAreaImageWidthPixels="{width}"
   GPano:CroppedAreaImageHeightPixels="{height}"
   GPano:CroppedAreaLeftPixels="0"
   GPano:CroppedAreaTopPixels="0"
   GPano:FullPanoWidthPixels="{width}"
   GPano:FullPanoHeightPixels="{height}"
   GPano:InitialViewHeadingDegrees="0.0"
   GPano:InitialViewPitchDegrees="0.0"
   GPano:InitialViewRollDegrees="0.0"
   GPano:InitialHorizontalFOVDegrees="90.0"/>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""


def build_exif(source: str | Path | None, width: int, height: int) -> bytes | None:
    """Copy the source EXIF (camera model, exposure, timestamp) and update size."""
    if piexif is None or source is None:
        return None
    try:
        exif_dict = piexif.load(str(source))
    except Exception:
        return None

    exif_dict.setdefault("0th", {})
    exif_dict.setdefault("Exif", {})
    exif_dict["0th"][piexif.ImageIFD.ImageDescription] = (
        b"Equirectangular 360 panorama converted from dual-fisheye"
    )
    exif_dict["0th"][piexif.ImageIFD.Software] = b"gear360-stitch"
    exif_dict["Exif"][piexif.ExifIFD.PixelXDimension] = width
    exif_dict["Exif"][piexif.ExifIFD.PixelYDimension] = height
    try:
        return piexif.dump(exif_dict)
    except Exception:
        return None


def build_xmp(width: int, height: int) -> bytes:
    return GPANO_XMP.format(width=width, height=height).encode("utf-8")


def save_panorama(
    image: np.ndarray,
    path: str | Path,
    *,
    quality: int = 95,
    exif: bytes | None = None,
    xmp: bool = True,
) -> None:
    """Save a BGR image as JPEG with optional EXIF and GPano XMP metadata."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    pil = Image.fromarray(rgb)
    kwargs = {"format": "JPEG", "quality": quality, "subsampling": 0}
    if exif:
        kwargs["exif"] = exif
    if xmp:
        kwargs["xmp"] = build_xmp(image.shape[1], image.shape[0])
    pil.save(path, **kwargs)
