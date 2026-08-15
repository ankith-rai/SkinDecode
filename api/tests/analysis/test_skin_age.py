"""The derived appearance range.

The properties tested here are the ones that keep it honest: it is a band, the band
widens when the system is less sure, and it never presents a number outside the range
the formula is defined over.
"""

from __future__ import annotations

from app.analysis.metrics.skin_age import (
    MAX_APPEARANCE_AGE,
    MIN_APPEARANCE_AGE,
    estimate,
)
from app.compliance.claims import MetricKey

SMOOTH = {
    MetricKey.wrinkles: 92.0,
    MetricKey.texture: 90.0,
    MetricKey.pigmentation: 88.0,
}
MARKED = {
    MetricKey.wrinkles: 22.0,
    MetricKey.texture: 26.0,
    MetricKey.pigmentation: 30.0,
}


def test_returns_none_without_usable_scores() -> None:
    assert estimate({}, confidence=0.9) is None
    assert estimate({MetricKey.wrinkles: float("nan")}, confidence=0.9) is None


def test_lower_appearance_scores_give_a_higher_range() -> None:
    smooth = estimate(SMOOTH, confidence=0.9)
    marked = estimate(MARKED, confidence=0.9)
    assert smooth is not None and marked is not None
    assert marked.centre > smooth.centre


def test_output_is_always_a_band_not_a_point() -> None:
    result = estimate(SMOOTH, confidence=1.0)
    assert result is not None
    assert result.high > result.low
    assert result.span >= 2


def test_lower_confidence_widens_the_band() -> None:
    """A vaguer answer is the correct response to a worse photo."""
    confident = estimate(MARKED, confidence=0.95)
    unsure = estimate(MARKED, confidence=0.15)
    assert confident is not None and unsure is not None
    assert unsure.span > confident.span


def test_band_stays_within_the_defined_range() -> None:
    for scores in (SMOOTH, MARKED, {MetricKey.wrinkles: 0.0}, {MetricKey.wrinkles: 100.0}):
        result = estimate(scores, confidence=0.1)
        assert result is not None
        assert result.low >= MIN_APPEARANCE_AGE
        assert result.high <= MAX_APPEARANCE_AGE


def test_partial_inputs_still_produce_an_estimate() -> None:
    """Missing metrics reweight the composite rather than blocking it."""
    result = estimate({MetricKey.wrinkles: 40.0}, confidence=0.6)
    assert result is not None
    assert MIN_APPEARANCE_AGE <= result.centre <= MAX_APPEARANCE_AGE


def test_appearance_load_is_retained_for_recalculation() -> None:
    """Keeping the composite means the mapping can change without re-analysing."""
    result = estimate(MARKED, confidence=0.8)
    assert result is not None
    assert 0.0 <= result.appearance_load <= 100.0


def test_estimate_is_deterministic() -> None:
    first = estimate(MARKED, confidence=0.77)
    second = estimate(MARKED, confidence=0.77)
    assert first == second
