"""Turning raw measurements into 0-100 scores, and setting per-metric confidence.

Provisional anchors — read this before trusting the scores
---------------------------------------------------------
`METRIC_SCALES` maps each metric's raw physical value onto a 0-100 score. Those
anchor values are **reasoned defaults, not empirically fitted ones**. Without a
labelled corpus of clinic photographs there is nothing to fit them against, so they
were chosen to place typical measurements sensibly across the range.

What this does and does not mean:

* Comparisons are sound. The raw pipeline is deterministic, so the same face in
  similar conditions produces the same numbers, and change over time is real.
* Absolute scores are not externally validated. A 72 does not correspond to any
  published population percentile.

Because `ScanMetric.raw_value` stores the underlying physical measurement, this
table can be refitted from accumulated clinic data later and every historical scan
rescored without re-analysing — or retaining — the original images. That is the
main reason raw values are persisted at all.

Confidence
----------
Confidence is *measured*, never assumed. It multiplies four independent factors:
image quality, how much of the region survived skin trimming, which landmark
backend ran, and — for the two colour metrics only — a skin-tone factor reflecting
the documented reduction in reliability at deeper tones. Any one of them being poor
lowers the number the patient sees.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np

from app.analysis.metrics.base import RawMeasurement
from app.compliance.claims import MetricKey


@dataclass(frozen=True, slots=True)
class MetricScale:
    """Anchors mapping a metric's raw value onto a 0-100 score.

    For every metric here a *higher* raw value means a less smooth, less even, or
    more marked appearance, so `best_raw` is the low end.
    """

    metric: MetricKey
    best_raw: float   # scores 100
    worst_raw: float  # scores 0
    unit: str


METRIC_SCALES: Final[dict[MetricKey, MetricScale]] = {
    # Robust standard deviation of ITA°, in degrees.
    MetricKey.pigmentation: MetricScale(MetricKey.pigmentation, 2.0, 16.0, "ITA° spread"),
    # Regional a* elevation above the face-wide median.
    MetricKey.redness: MetricScale(MetricKey.redness, 0.0, 6.0, "a* elevation"),
    # Band-passed micro-contrast, ×100.
    MetricKey.texture: MetricScale(MetricKey.texture, 1.5, 9.0, "micro-contrast"),
    # Counted pore openings per square centimetre.
    MetricKey.pores: MetricScale(MetricKey.pores, 10.0, 130.0, "pores/cm²"),
    # Mean top-tail Frangi ridge response, ×1000.
    MetricKey.wrinkles: MetricScale(MetricKey.wrinkles, 1.0, 14.0, "ridge strength"),
}

# Metrics whose signal is carried by colour, and which therefore lose reliability
# as melanin compresses the available range.
COLOUR_METRICS: Final[frozenset[MetricKey]] = frozenset(
    {MetricKey.pigmentation, MetricKey.redness}
)

# Fitzpatrick band boundaries in ITA°, following the standard classification.
_ITA_THRESHOLDS: Final[tuple[tuple[float, int], ...]] = (
    (55.0, 1),
    (41.0, 2),
    (28.0, 3),
    (10.0, 4),
    (-30.0, 5),
)

# Confidence multiplier for colour metrics by Fitzpatrick type. Deeper tones carry
# a real, physical reduction in erythema/pigmentation separability.
_TONE_CONFIDENCE: Final[dict[int, float]] = {
    1: 1.00,
    2: 1.00,
    3: 0.95,
    4: 0.85,
    5: 0.72,
    6: 0.62,
}

# Coverage below this contributes no usable confidence at all.
_MIN_USEFUL_COVERAGE: Final = 0.25


def normalize(metric: MetricKey, raw_value: float) -> float:
    """Map a raw measurement onto 0-100, clipped at both ends."""
    scale = METRIC_SCALES.get(metric)
    if scale is None or not np.isfinite(raw_value):
        return float("nan")

    span = scale.worst_raw - scale.best_raw
    if span == 0:  # pragma: no cover - guards a misconfigured table
        return float("nan")

    fraction = (raw_value - scale.best_raw) / span
    return float(np.clip((1.0 - fraction) * 100.0, 0.0, 100.0))


def fitzpatrick_from_ita(ita: float) -> int | None:
    """Estimate a Fitzpatrick type from median ITA°, or None if unmeasurable."""
    if not np.isfinite(ita):
        return None
    for threshold, fitzpatrick in _ITA_THRESHOLDS:
        if ita > threshold:
            return fitzpatrick
    return 6


def tone_confidence_factor(metric: MetricKey, fitzpatrick: int | None) -> float:
    """Confidence multiplier for `metric` at a given skin tone."""
    if metric not in COLOUR_METRICS or fitzpatrick is None:
        return 1.0
    return _TONE_CONFIDENCE.get(fitzpatrick, 0.7)


def measurement_confidence(
    *,
    metric: MetricKey,
    quality_confidence: float,
    coverage: float,
    backend_factor: float,
    fitzpatrick: int | None,
) -> float:
    """Combine every independent reliability factor into a single 0-1 value."""
    if coverage < _MIN_USEFUL_COVERAGE:
        return 0.0

    combined = (
        float(np.clip(quality_confidence, 0.0, 1.0))
        * float(np.clip(coverage, 0.0, 1.0))
        * float(np.clip(backend_factor, 0.0, 1.0))
        * tone_confidence_factor(metric, fitzpatrick)
    )
    return float(np.clip(combined, 0.0, 1.0))


def aggregate_score(
    scored: list[tuple[float, float]],
) -> tuple[float, float]:
    """Combine per-region `(score, confidence)` pairs into one overall pair.

    Regions are weighted by their confidence, so a region measured through glare or
    hair pulls the overall figure less than a cleanly measured one. Returns
    `(nan, 0.0)` when nothing usable was measured.
    """
    usable = [
        (score, confidence)
        for score, confidence in scored
        if np.isfinite(score) and confidence > 0
    ]
    if not usable:
        return float("nan"), 0.0

    scores = np.array([score for score, _ in usable], dtype=float)
    weights = np.array([confidence for _, confidence in usable], dtype=float)
    overall = float(np.average(scores, weights=weights))

    # Overall confidence is the mean of the contributing regions', mildly reduced
    # when few regions could be measured.
    coverage_factor = min(1.0, len(usable) / 4.0)
    return overall, float(np.clip(float(np.mean(weights)) * coverage_factor, 0.0, 1.0))


def scale_unit(metric: MetricKey) -> str:
    scale = METRIC_SCALES.get(metric)
    return scale.unit if scale else ""


def valid_measurements(measurements: list[RawMeasurement]) -> list[RawMeasurement]:
    return [measurement for measurement in measurements if measurement.is_valid]
