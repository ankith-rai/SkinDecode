"""Deterministic template narrative — the free default.

Produces the same prose for the same numbers, with no external call and no
per-scan cost. Because it is assembled from fixed clauses, it cannot drift into
clinical language, which makes it the safe default as well as the cheap one.

Tone rules it follows, matching `NARRATIVE_SYSTEM_RULES`: describe the photo rather
than the person, name where something appears rather than what it is, stay neutral,
and say plainly when photo quality limits the reading.
"""

from __future__ import annotations

from app.compliance.claims import assert_no_clinical_claims
from app.narrative.base import (
    MetricNarrative,
    NarrativeInput,
    NarrativeOutput,
    humanize_region,
)

PROVIDER_NAME = "template"

# Score bands used to choose wording.
STRONG_SCORE = 70.0
MODERATE_SCORE = 45.0


class TemplateNarrativeProvider:
    """Assembles the summary from fixed clauses."""

    name = PROVIDER_NAME

    async def write(self, data: NarrativeInput) -> NarrativeOutput:
        sentences: list[str] = []

        usable = data.usable_metrics
        if not usable:
            text = (
                "This photo could not be measured reliably enough to describe. "
                "Retaking it in even, indirect light with the face square to the "
                "camera should give a readable result."
            )
            assert_no_clinical_claims(text, context="template narrative")
            return NarrativeOutput(text=text, provider=PROVIDER_NAME)

        sentences.append(self._opening(data))

        best = data.best
        if best is not None and best.score >= MODERATE_SCORE:
            sentences.append(
                f"{best.label} scored highest at {best.score:.0f} out of 100, "
                f"appearing even across the areas measured."
            )

        weakest = data.weakest
        if weakest is not None and weakest is not best:
            sentences.append(self._weakest_sentence(weakest))

        if data.appearance_low is not None and data.appearance_high is not None:
            sentences.append(
                f"Combining smoothness, fine lines, and tone evenness, this photo "
                f"sits in an approximate {data.appearance_low}-{data.appearance_high} "
                f"appearance range — a wide cosmetic estimate, not a measure of age."
            )

        if data.overall_confidence < 0.45:
            sentences.append(
                "Photo quality limits how much can be read from these numbers, so "
                "treat them as rough and compare them only with similar photos."
            )
        elif data.overall_confidence < 0.75:
            sentences.append(
                "Photo quality is usable, though some of these numbers may shift on "
                "a retake."
            )

        text = " ".join(sentences)
        # Fail closed: even fixed clauses are checked, so an edit to this file that
        # introduced clinical language could not reach a patient.
        assert_no_clinical_claims(text, context="template narrative")
        return NarrativeOutput(text=text, provider=PROVIDER_NAME)

    def _opening(self, data: NarrativeInput) -> str:
        measured = len(data.usable_metrics)
        return (
            f"This photo was measured across {measured} appearance "
            f"{'attribute' if measured == 1 else 'attributes'}, "
            f"in seven areas of the face."
        )

    def _weakest_sentence(self, metric: MetricNarrative) -> str:
        where = (
            f" most noticeably around the {humanize_region(metric.strongest_region)}"
            if metric.strongest_region
            else ""
        )
        if metric.score >= STRONG_SCORE:
            return (
                f"{metric.label} also scored well at {metric.score:.0f}, showing"
                f" only slightly{where or ' in the areas measured'}."
            )
        if metric.score >= MODERATE_SCORE:
            return (
                f"{metric.label} scored {metric.score:.0f}, showing moderately"
                f"{where or ' in the areas measured'}."
            )
        return (
            f"{metric.label} scored lowest at {metric.score:.0f}, appearing most"
            f"{where or ' across the areas measured'} in this photo."
        )
