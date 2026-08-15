"""Upload intake: the security boundary for untrusted image bytes."""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from app.config import get_settings
from app.imaging.intake import ImageRejected, normalize_upload, sniff_mime
from tests.conftest import make_jpeg, make_png


def _plain_image(width: int = 900, height: int = 1200) -> np.ndarray:
    rng = np.random.default_rng(7)
    return rng.integers(60, 200, size=(height, width, 3), dtype=np.uint8)


def test_rejects_empty_upload() -> None:
    with pytest.raises(ImageRejected):
        normalize_upload(b"")


def test_rejects_non_image_bytes() -> None:
    with pytest.raises(ImageRejected, match="not a JPEG"):
        normalize_upload(b"#!/bin/sh\necho hello\n")


def test_rejects_file_with_image_extension_but_wrong_contents() -> None:
    """Format is decided by magic bytes, so a renamed script is still refused."""
    assert sniff_mime(b"GIF89a" + b"\x00" * 32) is None


def test_rejects_truncated_jpeg() -> None:
    data = make_jpeg(_plain_image())
    with pytest.raises(ImageRejected):
        normalize_upload(data[: len(data) // 3])


def test_rejects_oversized_upload() -> None:
    settings = get_settings()
    with pytest.raises(ImageRejected, match="larger than"):
        normalize_upload(b"\xff\xd8\xff" + b"\x00" * (settings.max_upload_bytes + 1))


def test_rejects_image_below_minimum_dimension() -> None:
    with pytest.raises(ImageRejected, match="too small"):
        normalize_upload(make_jpeg(_plain_image(width=200, height=240)))


def test_accepts_png_and_normalizes_to_jpeg() -> None:
    result = normalize_upload(make_png(_plain_image()))
    assert result.source_mime == "image/png"
    # Output is always a JPEG we produced, never the bytes we were given.
    assert result.jpeg_bytes.startswith(b"\xff\xd8\xff")
    assert result.rgb.shape == (1200, 900, 3)
    assert result.rgb.dtype == np.uint8


def test_strips_exif_including_gps() -> None:
    """EXIF routinely carries GPS coordinates; none of it may survive intake."""
    image = Image.fromarray(_plain_image())
    exif = image.getexif()
    exif[271] = "TestCamera"       # Make
    exif[306] = "2024:01:01 10:00:00"  # DateTime
    # GPS rationals are written as plain numbers; Pillow builds the numerator and
    # denominator itself.
    exif[34853] = {1: "N", 2: (51, 30, 0)}  # GPSInfo: latitude ref and value

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)

    result = normalize_upload(buffer.getvalue())

    with Image.open(io.BytesIO(result.jpeg_bytes)) as cleaned:
        assert not dict(cleaned.getexif())
        assert "exif" not in cleaned.info


def test_downscales_oversized_image_and_reports_it() -> None:
    settings = get_settings()
    oversized = settings.max_image_dimension + 400
    result = normalize_upload(make_jpeg(_plain_image(width=oversized, height=600)))

    assert result.was_downscaled is True
    assert max(result.width, result.height) == settings.max_image_dimension


def test_does_not_downscale_image_within_limits() -> None:
    result = normalize_upload(make_jpeg(_plain_image()))
    assert result.was_downscaled is False
    assert (result.width, result.height) == (900, 1200)


def test_normalization_is_deterministic() -> None:
    """Same bytes in, same bytes out — a prerequisite for reproducible scores."""
    data = make_jpeg(_plain_image())
    first = normalize_upload(data)
    second = normalize_upload(data)
    assert first.jpeg_bytes == second.jpeg_bytes
    assert np.array_equal(first.rgb, second.rgb)
