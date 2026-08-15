"""Shared test fixtures.

Face *detection* is deliberately not exercised here. A synthetic image that a real
detector accepts is difficult to construct and would make the suite depend on a model
download, so these fixtures build `FaceAnchors` directly and test everything
downstream of detection: region placement, the metrics, calibration, and quality.

The geometry below uses realistic proportions — face width roughly twice the
interocular distance — so regions land where they would on a real photograph.
"""

from __future__ import annotations

import io

import cv2
import numpy as np
import pytest
from PIL import Image

from app.analysis.landmarks import FaceAnchors
from app.analysis.metrics.base import ImageFeatures, build_features
from app.analysis.regions import RegionMask, RegionName, build_regions

IMAGE_WIDTH = 800
IMAGE_HEIGHT = 1000

# A mid-tone skin colour; individual tests override it to check tone independence.
SKIN_RGB = (206, 166, 142)
BACKGROUND_RGB = (28, 28, 34)

FACE_CENTRE = (400, 520)
FACE_AXES = (230, 265)


@pytest.fixture
def anchors() -> FaceAnchors:
    """Anchors matching `face_rgb`'s geometry. Interocular distance is 220 px."""
    return FaceAnchors(
        forehead_top=(400.0, 300.0),
        nasion=(400.0, 420.0),
        nose_tip=(400.0, 560.0),
        chin=(400.0, 780.0),
        eye_right_outer=(250.0, 430.0),
        eye_right_inner=(330.0, 430.0),
        eye_left_inner=(470.0, 430.0),
        eye_left_outer=(550.0, 430.0),
        mouth_right=(340.0, 660.0),
        mouth_left=(460.0, 660.0),
        face_right=(180.0, 520.0),
        face_left=(620.0, 520.0),
        bbox=(170, 290, 460, 500),
        backend="mediapipe",
        image_size=(IMAGE_WIDTH, IMAGE_HEIGHT),
    )


@pytest.fixture
def face_rgb() -> np.ndarray:
    """A featureless skin-toned face oval — the flat baseline for comparisons."""
    return make_face(SKIN_RGB)


@pytest.fixture
def features(face_rgb: np.ndarray, anchors: FaceAnchors) -> ImageFeatures:
    return build_features(face_rgb, scale=anchors.interocular_distance)


@pytest.fixture
def regions(face_rgb: np.ndarray, anchors: FaceAnchors) -> dict[RegionName, RegionMask]:
    return build_regions(face_rgb, anchors)


# ──────────────────────────────── builders ─────────────────────────────────


def make_face(skin: tuple[int, int, int] = SKIN_RGB) -> np.ndarray:
    """A uniform face oval on a dark background."""
    canvas = np.zeros((IMAGE_HEIGHT, IMAGE_WIDTH, 3), dtype=np.uint8)
    canvas[:, :] = BACKGROUND_RGB
    cv2.ellipse(canvas, FACE_CENTRE, FACE_AXES, 0, 0, 360, color=skin, thickness=-1)
    return canvas


def add_noise(
    rgb: np.ndarray, mask: np.ndarray, sigma: float, seed: int = 1234
) -> np.ndarray:
    """Add deterministic Gaussian noise inside `mask` — simulates rough texture."""
    rng = np.random.default_rng(seed)
    noisy = rgb.astype(np.float32).copy()
    noise = rng.normal(0.0, sigma, size=(int(mask.sum()), 3)).astype(np.float32)
    noisy[mask] += noise
    return np.clip(noisy, 0, 255).astype(np.uint8)


def tint(rgb: np.ndarray, mask: np.ndarray, delta: tuple[int, int, int]) -> np.ndarray:
    """Shift the colour of a masked area — simulates localised redness."""
    shifted = rgb.astype(np.int16).copy()
    for channel, amount in enumerate(delta):
        shifted[:, :, channel][mask] += amount
    return np.clip(shifted, 0, 255).astype(np.uint8)


def draw_lines(rgb: np.ndarray, centre: tuple[int, int], count: int = 6) -> np.ndarray:
    """Draw thin dark horizontal lines — simulates fine lines for the ridge filter."""
    marked = rgb.copy()
    x, y = centre
    for index in range(count):
        offset = (index - count // 2) * 7
        cv2.line(marked, (x - 70, y + offset), (x + 70, y + offset), (150, 115, 100), 2)
    return marked


def make_jpeg(rgb: np.ndarray, **save_kwargs: object) -> bytes:
    """Encode an array as JPEG bytes, optionally with EXIF."""
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="JPEG", **save_kwargs)  # type: ignore[arg-type]
    return buffer.getvalue()


def make_png(rgb: np.ndarray) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="PNG")
    return buffer.getvalue()
