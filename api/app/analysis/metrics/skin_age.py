"""Skin appearance range — a derived estimate, not a measurement.

This is the one figure in the report that is not measured from the image. It is a
weighted combination of the smoothness, fine-line, and tone-evenness scores, mapped
onto an age band by an explicit formula below.

Why a band and not a number
---------------------------
A single figure — "your skin age is 34" — would imply a precision that does not
exist here. There is no trained regressor behind it and no labelled ground truth to
fit one against, so a point estimate would be pseudo-precision in a patient record.
The output is therefore always an interval, and the interval **widens as confidence
falls**: a poorly lit photo produces a visibly vaguer answer rather than a
confidently wrong one.

Replacing this later
--------------------
When the clinic has accumulated consented, labelled photographs, this module is the
single place to swap for a trained model. Nothing else in the pipeline depends on
how the band is produced, only on its shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import numpy as np

from app.compliance.claims import MetricKey

# Contribution of each appearance score to the composite. Fine lines dominate
# because they track visible ageing most strongly; tone evenness contributes least
# because it is also driven by sun exposure and post-inflammatory marks at any age.
WEIGHTS: Final[dict[MetricKey, float]] = {
    MetricKey.wrinkles: 0.45,
    MetricKey.texture: 0.30,
    MetricKey.pigmentation: 0.25,
}

# The band is mapped into this range; the formula never reports outside it.
MIN_APPEARANCE_AGE: Final = 20.0
MAX_APPEARANCE_AGE: Final = 70.0

# Half-width of the reported interval, in years.
BASE_HALF_WIDTH: Final = 4.0          # irreducible: one photo, one moment
CONFIDENCE_HALF_WIDTH: Final = 5.0    # added as confidence falls to zero
LOAD_HALF_WIDTH: Final = 3.0          # added at the high-appearance-load end


@dataclass(frozen=True, slots=True)
class AppearanceRange:
    """An age band, with the composite that produced it."""

    low: float
    high: float
    centre: float
    confidence: float
    # 0-100, where higher means more visible ageing signs. Kept as the raw value so
    # the band can be recomputed if the mapping changes.
    appearance_load: float

    @property
    def span(self) -> float:
        return self.high - self.low


def estimate(
    scores: dict[MetricKey, float],
    *,
    confidence: float,
) -> AppearanceRange | None:
    """Combine appearance scores into a band, or None if inputs are unusable.

    `scores` are 0-100 where higher is a smoother, more even appearance.
    """
    contributions: list[tuple[float, float]] = []
    for metric, weight in WEIGHTS.items():
        score = scores.get(metric)
        if score is None or not np.isfinite(score):
            continue
        # Invert: appearance *load* rises as scores fall.
        contributions.append((100.0 - float(score), weight))

    if not contributions:
        return None

    values = np.array([value for value, _ in contributions], dtype=float)
    weights = np.array([weight for _, weight in contributions], dtype=float)
    load = float(np.average(values, weights=weights))

    centre = MIN_APPEARANCE_AGE + (load / 100.0) * (MAX_APPEARANCE_AGE - MIN_APPEARANCE_AGE)

    safe_confidence = float(np.clip(confidence, 0.0, 1.0))
    half_width = (
        BASE_HALF_WIDTH
        + CONFIDENCE_HALF_WIDTH * (1.0 - safe_confidence)
        + LOAD_HALF_WIDTH * (load / 100.0)
    )

    return AppearanceRange(
        low=round(max(MIN_APPEARANCE_AGE, centre - half_width)),
        high=round(min(MAX_APPEARANCE_AGE, centre + half_width)),
        centre=round(centre, 1),
        confidence=safe_confidence,
        appearance_load=round(load, 2),
    )
