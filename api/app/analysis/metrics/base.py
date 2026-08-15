"""Shared types for the metric implementations.

Every metric receives a prebuilt `ImageFeatures` bundle so colour-space and
gradient conversions happen once per scan rather than once per metric, and returns
`RawMeasurement` values in its own physical units. Turning those into 0-100 scores
is `calibration.py`'s job — keeping the two apart means stored raw values can be
rescored later without re-analysing (or retaining) the original image.

Scale invariance
----------------
`ImageFeatures.scale` is the interocular distance in pixels. Any metric with a
characteristic size — pore diameter, wrinkle width — must express it as a fraction
of this, so a 2 MP and a 12 MP photo of the same face measure the same.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np
from skimage.color import rgb2lab

from app.compliance.claims import MetricKey

# Interocular distance of a typical adult, used to convert the pixel scale into
# real-world units for density measurements.
TYPICAL_INTEROCULAR_MM: Final = 63.0


@dataclass(frozen=True, slots=True)
class RawMeasurement:
    """One metric measured in one region, in the metric's own units."""

    metric: MetricKey
    region: str
    raw_value: float
    # Share of the region that survived skin trimming, from `RegionMask.coverage`.
    coverage: float

    @property
    def is_valid(self) -> bool:
        return bool(np.isfinite(self.raw_value))


@dataclass(frozen=True, slots=True)
class ImageFeatures:
    """Colour-space and intensity representations shared by all metrics."""

    rgb: np.ndarray        # uint8 (H, W, 3)
    lab: np.ndarray        # float64 (H, W, 3): L* 0-100, a* / b* signed
    luminance: np.ndarray  # float32 (H, W), 0-255
    gray: np.ndarray       # float32 (H, W), 0-1
    scale: float           # interocular distance, pixels

    @property
    def pixels_per_mm(self) -> float:
        return self.scale / TYPICAL_INTEROCULAR_MM

    @property
    def shape(self) -> tuple[int, int]:
        return self.rgb.shape[0], self.rgb.shape[1]


def build_features(rgb: np.ndarray, scale: float) -> ImageFeatures:
    """Precompute every derived representation the metrics need."""
    as_float = rgb.astype(np.float32)
    luminance = 0.299 * as_float[:, :, 0] + 0.587 * as_float[:, :, 1] + 0.114 * as_float[:, :, 2]
    return ImageFeatures(
        rgb=rgb,
        lab=rgb2lab(rgb.astype(np.float64) / 255.0),
        luminance=luminance,
        gray=(luminance / 255.0).astype(np.float32),
        scale=max(scale, 1.0),
    )


def masked_values(channel: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Pixels of `channel` inside `mask`, as a 1-D array."""
    return channel[mask]


def robust_std(values: np.ndarray) -> float:
    """Standard deviation via median absolute deviation.

    Preferred over the plain standard deviation because a few surviving outliers —
    a stray hair, a mole, a glare speck — should not dominate a region's spread.
    The 1.4826 factor makes MAD consistent with σ for normally distributed data.
    """
    if values.size == 0:
        return float("nan")
    median = float(np.median(values))
    mad = float(np.median(np.abs(values - median)))
    return 1.4826 * mad
