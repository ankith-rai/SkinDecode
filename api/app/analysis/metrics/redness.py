"""Visible redness, measured as CIELAB a* elevation.

Method
------
Raw value is each region's median **a\\*** (the green-red axis in CIELAB) minus the
face-wide median a*. Two reasons for measuring elevation rather than absolute a*:

* Absolute a* varies with baseline skin tone and with the camera's white balance.
  Subtracting the face-wide median removes both, leaving *localised* redness —
  which is what "this cheek looks red" actually means.
* It keeps the metric from reading a deeper skin tone as inherent redness.

Known limitation, surfaced not hidden
-------------------------------------
Separating erythema from baseline pigmentation is genuinely harder on deeper skin
tones: melanin absorbs across the visible spectrum, compressing the a* range that
carries the redness signal. This is a physical property of reflectance
photography, not something a better formula fixes. `calibration.py` therefore
reduces this metric's confidence as ITA° falls, and the report shows that reduced
confidence next to the score rather than presenting one number as equally reliable
for everyone.
"""

from __future__ import annotations

import numpy as np

from app.analysis.metrics.base import ImageFeatures, RawMeasurement
from app.analysis.regions import RegionMask, RegionName, face_skin_mask
from app.compliance.claims import MetricKey


def measure(
    features: ImageFeatures, regions: dict[RegionName, RegionMask]
) -> list[RawMeasurement]:
    """Regional a* elevation above the face-wide baseline."""
    baseline = _face_baseline(features, regions)
    if not np.isfinite(baseline):
        return []

    a_star = features.lab[:, :, 1]
    measurements: list[RawMeasurement] = []
    for name, region in regions.items():
        if not region.is_measurable:
            continue
        regional = float(np.median(a_star[region.mask]))
        measurements.append(
            RawMeasurement(
                metric=MetricKey.redness,
                region=str(name),
                raw_value=regional - baseline,
                coverage=region.coverage,
            )
        )
    return measurements


def _face_baseline(features: ImageFeatures, regions: dict[RegionName, RegionMask]) -> float:
    """Median a* across all measurable skin, used as the neutral reference."""
    mask = face_skin_mask(regions)
    if mask.size == 0 or not mask.any():
        return float("nan")
    return float(np.median(features.lab[:, :, 1][mask]))
