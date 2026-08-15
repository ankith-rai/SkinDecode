"""Surface smoothness, measured as band-passed micro-contrast.

Method
------
Skin texture lives in a narrow band of spatial frequencies: finer than facial
shading, coarser than sensor noise. A difference-of-Gaussians band-pass isolates
it, with both sigmas specified in **millimetres** and converted to pixels through
the face scale, so the same physical texture measures the same at any resolution.

The region's robust spread in that band is then divided by its mean brightness.
That normalization matters twice over: it removes exposure differences between
photos, and it stops the metric from reading darker skin as smoother simply because
the same relief produces a smaller absolute swing in pixel values.
"""

from __future__ import annotations

import numpy as np
from skimage.filters import gaussian

from app.analysis.metrics.base import ImageFeatures, RawMeasurement, robust_std
from app.analysis.regions import RegionMask, RegionName
from app.compliance.claims import MetricKey

# Texture band, in millimetres of skin.
FINE_SIGMA_MM = 0.35
COARSE_SIGMA_MM = 1.40

# Floor for the brightness denominator, to avoid dividing by near-black regions.
_MIN_MEAN_GRAY = 0.02


def measure(
    features: ImageFeatures, regions: dict[RegionName, RegionMask]
) -> list[RawMeasurement]:
    """Micro-contrast per region. Higher raw values mean rougher-looking skin."""
    band = band_pass(features)

    measurements: list[RawMeasurement] = []
    for name, region in regions.items():
        if not region.is_measurable:
            continue
        mean_gray = max(float(np.mean(features.gray[region.mask])), _MIN_MEAN_GRAY)
        spread = robust_std(band[region.mask])
        measurements.append(
            RawMeasurement(
                metric=MetricKey.texture,
                region=str(name),
                # ×100 keeps the stored figure in a readable range.
                raw_value=(spread / mean_gray) * 100.0,
                coverage=region.coverage,
            )
        )
    return measurements


def band_pass(features: ImageFeatures) -> np.ndarray:
    """Difference-of-Gaussians isolating the skin-texture frequency band."""
    pixels_per_mm = features.pixels_per_mm
    fine = max(FINE_SIGMA_MM * pixels_per_mm, 0.6)
    coarse = max(COARSE_SIGMA_MM * pixels_per_mm, fine * 2.0)
    return gaussian(features.gray, sigma=fine) - gaussian(features.gray, sigma=coarse)
