"""Fine lines, measured with a Frangi ridge filter.

Method
------
Wrinkles are elongated dark ridges. The Frangi vesselness filter — built for
detecting blood vessels, and the standard tool for this shape of feature — responds
to exactly that structure while largely ignoring blobs and edges. Its sigma range
is set in millimetres so it targets real line widths regardless of resolution.

A region's raw value is the mean of its strongest responses (the top few percent of
pixels), divided by mean brightness. Using the top tail rather than the whole-region
mean matters because a wrinkle occupies a small fraction of a region: averaging
everything would bury a deep line among the smooth skin surrounding it.
"""

from __future__ import annotations

import numpy as np
from skimage.filters import frangi

from app.analysis.metrics.base import ImageFeatures, RawMeasurement
from app.analysis.regions import RegionMask, RegionName
from app.compliance.claims import MetricKey

# Line widths to look for, in millimetres.
MIN_LINE_MM = 0.20
MAX_LINE_MM = 0.90
SIGMA_STEPS = 4

# Fraction of each region's strongest responses that define its score.
TOP_RESPONSE_FRACTION = 0.04

_MIN_MEAN_GRAY = 0.02


def measure(
    features: ImageFeatures, regions: dict[RegionName, RegionMask]
) -> list[RawMeasurement]:
    """Ridge strength per region. Higher raw values mean more visible fine lines."""
    response = ridge_response(features)

    measurements: list[RawMeasurement] = []
    for name, region in regions.items():
        if not region.is_measurable:
            continue

        values = response[region.mask]
        if values.size == 0:
            continue

        cutoff = float(np.quantile(values, 1.0 - TOP_RESPONSE_FRACTION))
        strongest = values[values >= cutoff]
        if strongest.size == 0:  # pragma: no cover - degenerate flat region
            strongest = values

        mean_gray = max(float(np.mean(features.gray[region.mask])), _MIN_MEAN_GRAY)
        measurements.append(
            RawMeasurement(
                metric=MetricKey.wrinkles,
                region=str(name),
                # Frangi responses are small; ×1000 keeps stored values readable.
                raw_value=(float(np.mean(strongest)) / mean_gray) * 1000.0,
                coverage=region.coverage,
            )
        )
    return measurements


def ridge_response(features: ImageFeatures) -> np.ndarray:
    """Frangi response tuned to fine-line widths at this image's scale."""
    pixels_per_mm = features.pixels_per_mm
    low = max(MIN_LINE_MM * pixels_per_mm, 0.7)
    high = max(MAX_LINE_MM * pixels_per_mm, low * 1.5)
    sigmas = np.linspace(low, high, SIGMA_STEPS)

    # black_ridges=True: creases are darker than the skin around them.
    return frangi(features.gray, sigmas=sigmas, black_ridges=True)
