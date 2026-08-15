"""Narrative provider interface.

The report's prose sits behind this interface so the application runs at zero cost
by default (`template`) and can use Claude when a key is configured, with identical
report structure either way. Nothing downstream knows which one ran, except that
`Report.narrative_provider` records it for provenance.

Both implementations receive only *numbers and region names* — never the image, and
never free-form clinical context. That is what keeps generated prose anchored to
what was actually measured.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class MetricNarrative:
    """One metric, reduced to what the narrative is allowed to talk about."""

    key: str
    label: str
    score: float
    confidence: float
    strongest_region: str | None


@dataclass(frozen=True, slots=True)
class NarrativeInput:
    """The complete, and only, input a narrative provider may use."""

    metrics: list[MetricNarrative]
    overall_confidence: float
    confidence_band: str
    appearance_low: int | None
    appearance_high: int | None
    quality_hints: list[str]

    @property
    def usable_metrics(self) -> list[MetricNarrative]:
        """Metrics with a confidence worth describing at all."""
        return [metric for metric in self.metrics if metric.confidence > 0.0]

    @property
    def best(self) -> MetricNarrative | None:
        usable = self.usable_metrics
        return max(usable, key=lambda metric: metric.score) if usable else None

    @property
    def weakest(self) -> MetricNarrative | None:
        usable = self.usable_metrics
        return min(usable, key=lambda metric: metric.score) if usable else None


@dataclass(frozen=True, slots=True)
class NarrativeOutput:
    text: str
    provider: str
    model: str | None = None


class NarrativeProvider(Protocol):
    """Writes the patient-facing summary for one scan."""

    name: str

    async def write(self, data: NarrativeInput) -> NarrativeOutput: ...


def humanize_region(region: str) -> str:
    """Region key to patient-facing wording."""
    return {
        "forehead": "forehead",
        "cheek_right": "right cheek",
        "cheek_left": "left cheek",
        "nose": "nose",
        "periocular_right": "area beside the right eye",
        "periocular_left": "area beside the left eye",
        "chin": "chin",
        "overall": "face overall",
    }.get(region, region.replace("_", " "))
