"""Suggestion rules.

The behaviour that matters most here is the refusal to advise on an unreliable
measurement, and saying so rather than staying silent.
"""

from __future__ import annotations

from app.compliance.claims import METRICS, MetricKey
from app.recommendations.rules import (
    FOCUS_THRESHOLD,
    MAX_SUGGESTIONS,
    MIN_CONFIDENCE_TO_ADVISE,
    build,
)

CONFIDENT = 0.85


def test_sun_protection_is_always_suggested() -> None:
    """Its association holds regardless of today's scores, so it is unconditional."""
    excellent = {metric: (95.0, CONFIDENT) for metric in METRICS if metric != MetricKey.skin_age}
    result = build(excellent)
    assert any(suggestion.key == "sunscreen" for suggestion in result.suggestions)


def test_low_score_adds_relevant_suggestions() -> None:
    result = build({MetricKey.wrinkles: (25.0, CONFIDENT)})
    keys = {suggestion.key for suggestion in result.suggestions}
    # The retinoid entry is the catalogue's primary fine-line association.
    assert "retinoid" in keys


def test_suggestions_relate_to_the_metric_that_triggered_them() -> None:
    result = build({MetricKey.redness: (20.0, CONFIDENT)})
    triggered = [s for s in result.suggestions if s.key != "sunscreen"]
    assert triggered
    for suggestion in triggered:
        assert str(MetricKey.redness) in suggestion.related_metrics


def test_good_scores_produce_no_extra_suggestions() -> None:
    result = build({MetricKey.texture: (FOCUS_THRESHOLD + 15.0, CONFIDENT)})
    assert [s.key for s in result.suggestions] == ["sunscreen"]


def test_unreliable_measurement_produces_no_advice() -> None:
    """Advising on a measurement the system does not trust would be worse than silence."""
    result = build({MetricKey.redness: (18.0, MIN_CONFIDENCE_TO_ADVISE - 0.05)})
    keys = {suggestion.key for suggestion in result.suggestions}
    assert keys == {"sunscreen"}


def test_skipped_metrics_are_named_rather_than_silently_dropped() -> None:
    result = build({MetricKey.redness: (18.0, 0.05)})
    assert METRICS[MetricKey.redness].label in result.skipped_low_confidence


def test_suggestion_count_is_capped() -> None:
    """A ten-item routine is not a routine anyone follows."""
    everything_poor = {
        metric: (10.0, CONFIDENT) for metric in METRICS if metric != MetricKey.skin_age
    }
    result = build(everything_poor)
    assert len(result.suggestions) <= MAX_SUGGESTIONS


def test_no_duplicate_suggestions() -> None:
    everything_poor = {
        metric: (15.0, CONFIDENT) for metric in METRICS if metric != MetricKey.skin_age
    }
    keys = [suggestion.key for suggestion in build(everything_poor).suggestions]
    assert len(keys) == len(set(keys))


def test_worst_scoring_metric_is_addressed_first() -> None:
    result = build(
        {
            MetricKey.wrinkles: (55.0, CONFIDENT),
            MetricKey.redness: (12.0, CONFIDENT),
        }
    )
    non_foundation = [s for s in result.suggestions if s.key != "sunscreen"]
    assert non_foundation
    assert str(MetricKey.redness) in non_foundation[0].related_metrics


def test_derived_appearance_range_is_not_advised_on() -> None:
    """It is a composite of other metrics, so acting on it directly would double-count."""
    result = build({MetricKey.skin_age: (20.0, CONFIDENT)})
    assert [s.key for s in result.suggestions] == ["sunscreen"]


def test_output_is_json_serializable() -> None:
    """`Report.suggestions` is a JSONB column."""
    import json

    payload = build({MetricKey.pores: (30.0, CONFIDENT)}).to_json()
    assert json.loads(json.dumps(payload)) == payload
