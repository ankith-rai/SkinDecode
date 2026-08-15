"""Heatmap overlays showing *where* each metric is strongest.

A score alone invites the question "where?". These overlays answer it by rendering
each metric's spatial response over the photo, restricted to measured skin.

Two deliberate rendering choices:

* **A single-hue ramp**, amber through red, rather than a rainbow. Rainbow
  colormaps create apparent boundaries where the data is smooth and are hard to
  read for the most common forms of colour vision deficiency; a single hue with
  rising intensity reads monotonically for everyone.
* **Only the upper tail is tinted.** Highlighting starts above a region's own
  60th percentile, so the overlay marks the notable areas instead of washing the
  whole face in colour and implying findings everywhere.

There is no overlay for the appearance range: it is derived from other scores
rather than measured at any location, and inventing a heatmap for it would imply
spatial evidence that does not exist.
"""

from __future__ import annotations

from typing import Final

import cv2
import numpy as np

from app.analysis.metrics import pigmentation, pores, texture, wrinkles
from app.analysis.metrics.base import ImageFeatures
from app.compliance.claims import MetricKey

# Percentile within measured skin where tinting begins and where it saturates.
LOW_PERCENTILE: Final = 60.0
HIGH_PERCENTILE: Final = 98.0

MAX_ALPHA: Final = 0.68
# How far the base photo is desaturated so the tint reads clearly against it.
BASE_DESATURATION: Final = 0.35

# Amber → red, as RGB endpoints.
_RAMP_LOW: Final = np.array([255, 193, 74], dtype=np.float32)
_RAMP_HIGH: Final = np.array([197, 32, 32], dtype=np.float32)

PNG_CONTENT_TYPE: Final = "image/png"


def build_overlays(
    features: ImageFeatures, skin_mask: np.ndarray
) -> dict[MetricKey, bytes]:
    """Render a PNG overlay per measurable metric, keyed by metric."""
    if skin_mask.size == 0 or not skin_mask.any():
        return {}

    responses = response_maps(features)
    overlays: dict[MetricKey, bytes] = {}
    for metric, response in responses.items():
        encoded = _render(features.rgb, response, skin_mask)
        if encoded is not None:
            overlays[metric] = encoded
    return overlays


def response_maps(features: ImageFeatures) -> dict[MetricKey, np.ndarray]:
    """Spatial response for each metric, in arbitrary per-metric units.

    Each map is oriented so that *higher means more of the thing being shown* —
    more uneven, redder, rougher, more pores, more lines.
    """
    ita = pigmentation.ita_map(features)
    a_star = features.lab[:, :, 1]

    return {
        # Deviation from the face-wide median tone: unevenness, not darkness.
        MetricKey.pigmentation: np.abs(ita - float(np.median(ita))),
        MetricKey.redness: a_star - float(np.median(a_star)),
        MetricKey.texture: np.abs(texture.band_pass(features)),
        MetricKey.pores: pores.pore_response(features),
        MetricKey.wrinkles: wrinkles.ridge_response(features),
    }


def _render(rgb: np.ndarray, response: np.ndarray, skin_mask: np.ndarray) -> bytes | None:
    """Composite one response map over the photo and encode it as PNG."""
    values = response[skin_mask]
    if values.size == 0:
        return None

    low = float(np.percentile(values, LOW_PERCENTILE))
    high = float(np.percentile(values, HIGH_PERCENTILE))
    if not np.isfinite(low) or not np.isfinite(high) or high <= low:
        # A flat response has nothing to highlight; omit rather than render noise.
        return None

    intensity = np.clip((response - low) / (high - low), 0.0, 1.0).astype(np.float32)
    intensity[~skin_mask] = 0.0

    base = _desaturate(rgb)
    tint = _ramp(intensity)
    alpha = (intensity * MAX_ALPHA)[:, :, np.newaxis]

    composited = np.clip(base * (1.0 - alpha) + tint * alpha, 0, 255).astype(np.uint8)

    success, buffer = cv2.imencode(".png", cv2.cvtColor(composited, cv2.COLOR_RGB2BGR))
    if not success:  # pragma: no cover - encoder failure
        return None
    return bytes(buffer.tobytes())


def _desaturate(rgb: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gray_rgb = np.repeat(gray[:, :, np.newaxis], 3, axis=2)
    return rgb.astype(np.float32) * (1.0 - BASE_DESATURATION) + gray_rgb * BASE_DESATURATION


def _ramp(intensity: np.ndarray) -> np.ndarray:
    """Map 0-1 intensity onto the amber-to-red ramp."""
    weights = intensity[:, :, np.newaxis]
    return _RAMP_LOW * (1.0 - weights) + _RAMP_HIGH * weights
