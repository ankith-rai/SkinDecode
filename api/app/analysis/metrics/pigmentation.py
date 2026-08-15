"""Tone evenness, measured in CIELAB.

Method
------
Each region's tone spread is the robust standard deviation of its **ITA°**
(Individual Typology Angle), the standard dermatological measure of skin
lightness:

    ITA° = arctan((L* - 50) / b*) · 180/π

ITA° is used rather than raw L* because it combines lightness and yellow-blue
balance the way skin actually varies, and because it is the same quantity the
Fitzpatrick-band literature is expressed in. A low spread means an even tone.

Reporting spread rather than absolute darkness is deliberate: absolute ITA° says
what someone's skin tone *is*, which is not a cosmetic finding and not something
this product should score. Evenness is what a patient asked about.

The same module supplies `estimate_ita`, whose whole-face median feeds
`calibration.py` when a Fitzpatrick type has not been recorded.
"""

from __future__ import annotations

import numpy as np

from app.analysis.metrics.base import ImageFeatures, RawMeasurement, robust_std
from app.analysis.regions import RegionMask, RegionName
from app.compliance.claims import MetricKey

# Below this, b* is too close to zero for the arctangent to be stable.
_MIN_B_STAR = 1e-3


def measure(
    features: ImageFeatures, regions: dict[RegionName, RegionMask]
) -> list[RawMeasurement]:
    """Robust ITA° spread per region. Higher raw values mean less even tone."""
    measurements: list[RawMeasurement] = []
    for name, region in regions.items():
        if not region.is_measurable:
            continue
        ita = _ita_values(features, region.mask)
        measurements.append(
            RawMeasurement(
                metric=MetricKey.pigmentation,
                region=str(name),
                raw_value=robust_std(ita),
                coverage=region.coverage,
            )
        )
    return measurements


def estimate_ita(features: ImageFeatures, mask: np.ndarray) -> float:
    """Median ITA° across `mask` — the tone estimate used for calibration."""
    if not mask.any():
        return float("nan")
    return float(np.median(_ita_values(features, mask)))


def _ita_values(features: ImageFeatures, mask: np.ndarray) -> np.ndarray:
    return ita_map(features)[mask]


def ita_map(features: ImageFeatures) -> np.ndarray:
    """Full-image ITA°, used for measurement and for the tone-evenness overlay."""
    lightness = features.lab[:, :, 0]
    blue_yellow = features.lab[:, :, 2]
    # Guard the arctangent against a vanishing denominator without discarding pixels.
    safe_b = np.where(np.abs(blue_yellow) < _MIN_B_STAR, _MIN_B_STAR, blue_yellow)
    return np.degrees(np.arctan((lightness - 50.0) / safe_b))
