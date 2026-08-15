"""Turning scores into routine suggestions.

Rules, and the reasoning behind them:

* **Sun protection is always suggested.** It is the one step whose association with
  keeping tone even and fine lines less visible holds regardless of today's scores.
* **Only confidently measured attributes drive advice.** If a metric's confidence is
  below `MIN_CONFIDENCE_TO_ADVISE`, no suggestion is derived from it and it is
  reported as skipped. Advising someone to change their routine on the basis of a
  measurement the system does not trust would be worse than saying nothing.
* **Worst-scoring attributes come first**, so the list leads with what the patient
  most likely asked about.
* **The list is capped.** Ten suggestions is not a routine anyone follows; five is.

Suggestions are generated from this table, never by the language model. The model
only writes prose around numbers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Final

import numpy as np

from app.compliance.claims import METRICS, MetricKey
from app.recommendations.catalog import CATALOG, Ingredient, for_metric

# A score below this makes an attribute a focus for suggestions.
FOCUS_THRESHOLD: Final = 60.0
# Below this confidence, an attribute drives no advice at all.
MIN_CONFIDENCE_TO_ADVISE: Final = 0.30
MAX_SUGGESTIONS: Final = 5
# Most suggestions per focus attribute, so one low score cannot fill the list.
MAX_PER_METRIC: Final = 2


@dataclass(frozen=True, slots=True)
class Suggestion:
    key: str
    title: str
    detail: str
    slot: str
    related_metrics: list[str]
    caution: str | None = None


@dataclass(frozen=True, slots=True)
class SuggestionSet:
    """Suggestions, plus what was deliberately left out and why."""

    suggestions: list[Suggestion] = field(default_factory=list)
    # Attributes measured too unreliably to advise on.
    skipped_low_confidence: list[str] = field(default_factory=list)

    def to_json(self) -> list[dict[str, Any]]:
        """Serializable form for `Report.suggestions`."""
        return [asdict(suggestion) for suggestion in self.suggestions]


def build(metrics: dict[MetricKey, tuple[float, float]]) -> SuggestionSet:
    """Derive suggestions from `{metric: (score, confidence)}`."""
    chosen: dict[str, Suggestion] = {}
    skipped: list[str] = []

    # Foundation step, independent of scores.
    chosen[CATALOG["sunscreen"].key] = _to_suggestion(
        CATALOG["sunscreen"], related=[MetricKey.pigmentation, MetricKey.wrinkles]
    )

    focus: list[tuple[MetricKey, float]] = []
    for metric, (score, confidence) in metrics.items():
        if metric is MetricKey.skin_age:
            continue  # derived, not something to act on directly
        if not np.isfinite(score):
            continue
        if confidence < MIN_CONFIDENCE_TO_ADVISE:
            skipped.append(METRICS[metric].label if metric in METRICS else str(metric))
            continue
        if score < FOCUS_THRESHOLD:
            focus.append((metric, score))

    # Worst first: lead with what stands out most.
    focus.sort(key=lambda item: item[1])

    for metric, _score in focus:
        added = 0
        for entry in for_metric(metric):
            if len(chosen) >= MAX_SUGGESTIONS:
                break
            if added >= MAX_PER_METRIC:
                break
            if entry.key in chosen:
                continue
            chosen[entry.key] = _to_suggestion(entry, related=[metric])
            added += 1
        if len(chosen) >= MAX_SUGGESTIONS:
            break

    return SuggestionSet(
        suggestions=list(chosen.values()),
        skipped_low_confidence=sorted(set(skipped)),
    )


def _to_suggestion(entry: Ingredient, *, related: list[MetricKey]) -> Suggestion:
    return Suggestion(
        key=entry.key,
        title=entry.name,
        detail=entry.summary,
        slot=entry.slot,
        related_metrics=[str(metric) for metric in related],
        caution=entry.caution,
    )
