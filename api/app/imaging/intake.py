"""Validate, sanitize, and normalize an uploaded image.

Everything an upload endpoint should distrust is handled here, in order:

1. **Size cap** before decoding, so a huge body is rejected cheaply.
2. **Magic-byte sniffing** rather than trusting the filename or the client's
   declared content type.
3. **Decompression-bomb limits** via an explicit pixel ceiling, so a small file
   cannot expand into gigabytes of raster.
4. **Orientation applied, then all metadata dropped.** EXIF routinely carries GPS
   coordinates, device serial numbers, and timestamps. The rotation flag is applied
   to the pixels first so the image still looks right, then the pixel data is
   rebuilt into a fresh image that carries no metadata at all.
5. **Re-encode to a normalized JPEG.** This means the bytes we store are ones we
   produced, not attacker-supplied ones — which defuses polyglot files that are
   simultaneously a valid image and a valid script.

The result is the only representation the rest of the pipeline sees.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Final

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings

# Pillow's own bomb guard. 64 MP is far above any legitimate clinic photo and far
# below a memory-exhausting raster.
MAX_DECODED_PIXELS: Final = 64_000_000
Image.MAX_IMAGE_PIXELS = MAX_DECODED_PIXELS

NORMALIZED_QUALITY: Final = 92
NORMALIZED_CONTENT_TYPE: Final = "image/jpeg"

_MAGIC_SIGNATURES: Final[tuple[tuple[bytes, str], ...]] = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
)
_WEBP_PREFIX: Final = b"RIFF"
_WEBP_TAG: Final = b"WEBP"


class ImageRejected(Exception):
    """An upload that must not be analysed.

    `reason` is safe to show a user; it never echoes file contents.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class NormalizedImage:
    """A sanitized image plus the array the analysis pipeline works on."""

    jpeg_bytes: bytes
    rgb: np.ndarray  # uint8, shape (H, W, 3)
    width: int
    height: int
    source_mime: str
    was_downscaled: bool

    @property
    def megapixels(self) -> float:
        return (self.width * self.height) / 1_000_000


def sniff_mime(data: bytes) -> str | None:
    """Identify the format from its leading bytes, ignoring any declared type."""
    for signature, mime in _MAGIC_SIGNATURES:
        if data.startswith(signature):
            return mime
    if data[:4] == _WEBP_PREFIX and data[8:12] == _WEBP_TAG:
        return "image/webp"
    return None


def normalize_upload(data: bytes) -> NormalizedImage:
    """Run the full intake pipeline, or raise `ImageRejected`."""
    settings = get_settings()

    if not data:
        raise ImageRejected("The uploaded file is empty.")
    if len(data) > settings.max_upload_bytes:
        limit_mb = settings.max_upload_bytes / (1024 * 1024)
        raise ImageRejected(f"Image is larger than the {limit_mb:.0f} MB limit.")

    source_mime = sniff_mime(data)
    if source_mime is None:
        raise ImageRejected("File is not a JPEG, PNG, or WebP image.")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            # verify() catches truncated and structurally broken files, but leaves
            # the image unusable afterwards, so the real decode is a second open.
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ImageRejected("Image file is damaged or incomplete.") from exc
    except Image.DecompressionBombError as exc:
        raise ImageRejected("Image dimensions are unreasonably large.") from exc

    try:
        with Image.open(io.BytesIO(data)) as decoded:
            oriented = ImageOps.exif_transpose(decoded) or decoded
            rgb_image = oriented.convert("RGB")

            # Rebuild from raw pixels: the new image inherits no EXIF, ICC, XMP, or
            # any other metadata block from the original.
            stripped = Image.frombytes("RGB", rgb_image.size, rgb_image.tobytes())
    except Image.DecompressionBombError as exc:
        raise ImageRejected("Image dimensions are unreasonably large.") from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageRejected("Image could not be read.") from exc

    width, height = stripped.size
    if min(width, height) < settings.min_image_dimension:
        raise ImageRejected(
            f"Image is too small to analyse. The shorter side must be at least "
            f"{settings.min_image_dimension} pixels."
        )

    was_downscaled = False
    longest = max(width, height)
    if longest > settings.max_image_dimension:
        scale = settings.max_image_dimension / longest
        target = (max(1, round(width * scale)), max(1, round(height * scale)))
        stripped = stripped.resize(target, Image.Resampling.LANCZOS)
        width, height = stripped.size
        was_downscaled = True

    buffer = io.BytesIO()
    stripped.save(buffer, format="JPEG", quality=NORMALIZED_QUALITY, optimize=True)

    return NormalizedImage(
        jpeg_bytes=buffer.getvalue(),
        rgb=np.asarray(stripped, dtype=np.uint8),
        width=width,
        height=height,
        source_mime=source_mime,
        was_downscaled=was_downscaled,
    )
