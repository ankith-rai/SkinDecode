"""Calibration: score mapping, tone estimation, and confidence combination."""

from __future__ import annotations

import math

import pytest

from app.analysis.calibration import (
    COLOUR_METRICS,
    METRIC_SCALES,
    aggregate_score,
    fitzpatrick_from_ita,
    measurement_confidence,
    normalize,
    tone_confidence_factor,
)
from app.compliance.claims import MetricKey


@pytest.mark.parametrize("metric", list(METRIC_SCALES))
def test_best_and_worst_anchors_map_to_full_range(metric: MetricKey) -> None:
    scale = METRIC_SCALES[metric]
    assert normalize(metric, scale.best_raw) == pytest.approx(100.0)
    assert normalize(metric, scale.worst_raw) == pytest.approx(0.0)


@pytest.mark.parametrize("metric", list(METRIC_SCALES))
def test_scores_are_clamped_beyond_the_anchors(metric: MetricKey) -> None:
    scale = METRIC_SCALES[metric]
    span = scale.worst_raw - scale.best_raw
    assert normalize(metric, scale.best_raw - span) == 100.0
    assert normalize(metric, scale.worst_raw + span) == 0.0


@pytest.mark.parametrize("metric", list(METRIC_SCALES))
def test_higher_raw_value_never_scores_better(metric: MetricKey) -> None:
    """Every metric is oriented so a larger measurement means a lower score."""
    scale = METRIC_SCALES[metric]
    midpoint = (scale.best_raw + scale.worst_raw) / 2
    assert normalize(metric, midpoint) < normalize(metric, scale.best_raw)


def test_non_finite_raw_value_yields_nan() -> None:
    assert math.isnan(normalize(MetricKey.texture, float("nan")))


@pytest.mark.parametrize(
    ("ita", "expected"),
    [(60.0, 1), (48.0, 2), (34.0, 3), (18.0, 4), (0.0, 5), (-40.0, 6)],
)
def test_fitzpatrick_bands_follow_standard_thresholds(ita: float, expected: int) -> None:
    assert fitzpatrick_from_ita(ita) == expected


def test_fitzpatrick_is_none_when_unmeasurable() -> None:
    assert fitzpatrick_from_ita(float("nan")) is None


def test_colour_metrics_lose_confidence_at_deeper_tones() -> None:
    """The documented limitation is applied, not merely written down."""
    for metric in COLOUR_METRICS:
        light = tone_confidence_factor(metric, 1)
        deep = tone_confidence_factor(metric, 6)
        assert deep < light
        assert deep > 0.0


def test_non_colour_metrics_are_unaffected_by_tone() -> None:
    """Texture, pores, and lines are measured from relief, not colour."""
    for metric in (MetricKey.texture, MetricKey.pores, MetricKey.wrinkles):
        assert tone_confidence_factor(metric, 6) == 1.0
        assert tone_confidence_factor(metric, 1) == 1.0


def test_confidence_is_zero_below_the_coverage_floor() -> None:
    """A region that was almost entirely trimmed away yields no usable confidence."""
    assert (
        measurement_confidence(
            metric=MetricKey.texture,
            quality_confidence=1.0,
            coverage=0.05,
            backend_factor=1.0,
            fitzpatrick=2,
        )
        == 0.0
    )


def test_poor_quality_drags_confidence_down() -> None:
    good = measurement_confidence(
        metric=MetricKey.texture,
        quality_confidence=0.95,
        coverage=1.0,
        backend_factor=1.0,
        fitzpatrick=2,
    )
    poor = measurement_confidence(
        metric=MetricKey.texture,
        quality_confidence=0.20,
        coverage=1.0,
        backend_factor=1.0,
        fitzpatrick=2,
    )
    assert poor < good


def test_fallback_backend_reduces_confidence() -> None:
    """A coarse backend must not produce equally confident numbers."""
    precise = measurement_confidence(
        metric=MetricKey.pores,
        quality_confidence=0.9,
        coverage=1.0,
        backend_factor=1.0,
        fitzpatrick=3,
    )
    coarse = measurement_confidence(
        metric=MetricKey.pores,
        quality_confidence=0.9,
        coverage=1.0,
        backend_factor=0.6,
        fitzpatrick=3,
    )
    assert coarse < precise


def test_aggregate_weights_towards_confident_regions() -> None:
    """A confidently measured region should pull the overall score more."""
    weighted = aggregate_score([(90.0, 0.9), (30.0, 0.1)])[0]
    assert weighted > 70.0


def test_aggregate_returns_nan_when_nothing_usable() -> None:
    score, confidence = aggregate_score([(float("nan"), 0.9), (40.0, 0.0)])
    assert math.isnan(score)
    assert confidence == 0.0


def test_aggregate_penalises_having_few_measurable_regions() -> None:
    many = aggregate_score([(70.0, 0.8)] * 4)[1]
    few = aggregate_score([(70.0, 0.8)])[1]
    assert few < many
