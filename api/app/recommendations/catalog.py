"""Cosmetic ingredient catalogue.

Scope and wording
-----------------
Entries describe ingredients commonly used in over-the-counter cosmetic routines,
and are worded to describe *appearance* only. No entry claims to change a medical
condition, and none promises an outcome or a timeline — both would be claims this
product must not make, and `tests/test_claims.py` enforces that mechanically over
this file.

Where an ingredient has a well-known suitability caveat, it is stated as a reason to
ask a professional rather than as advice this application gives.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.compliance.claims import MetricKey


@dataclass(frozen=True, slots=True)
class Ingredient:
    """One catalogue entry."""

    key: str
    name: str
    # Which measured attributes this is commonly associated with.
    focus: tuple[MetricKey, ...]
    # "morning", "evening", or "either".
    slot: str
    summary: str
    caution: str | None = None


CATALOG: Final[dict[str, Ingredient]] = {
    "sunscreen": Ingredient(
        key="sunscreen",
        name="Broad-spectrum sunscreen (SPF 30+)",
        focus=(MetricKey.pigmentation, MetricKey.wrinkles, MetricKey.texture),
        slot="morning",
        summary=(
            "Daily sun protection is the step most consistently associated with "
            "keeping tone even and fine lines from becoming more visible over time. "
            "It is worth using regardless of what the other scores show."
        ),
    ),
    "niacinamide": Ingredient(
        key="niacinamide",
        name="Niacinamide",
        focus=(MetricKey.redness, MetricKey.pores, MetricKey.pigmentation),
        slot="either",
        summary=(
            "Commonly included in routines aimed at the look of uneven tone, visible "
            "redness, and prominent pores. Generally well tolerated."
        ),
    ),
    "vitamin_c": Ingredient(
        key="vitamin_c",
        name="Vitamin C (ascorbic acid)",
        focus=(MetricKey.pigmentation,),
        slot="morning",
        summary=(
            "An antioxidant used in routines focused on the appearance of uneven "
            "tone and dullness. Often paired with morning sun protection."
        ),
        caution="Can sting on sensitive skin; lower concentrations are gentler.",
    ),
    "azelaic_acid": Ingredient(
        key="azelaic_acid",
        name="Azelaic acid",
        focus=(MetricKey.redness, MetricKey.pigmentation),
        slot="either",
        summary=(
            "Used in routines addressing both visible redness and uneven tone, which "
            "makes it a common choice when those two appear together."
        ),
    ),
    "retinoid": Ingredient(
        key="retinoid",
        name="Retinol or another cosmetic retinoid",
        focus=(MetricKey.wrinkles, MetricKey.texture, MetricKey.pores),
        slot="evening",
        summary=(
            "One of the most established cosmetic ingredients for the appearance of "
            "fine lines and rough texture. Introduced gradually — two or three "
            "evenings a week to begin with."
        ),
        caution=(
            "Increases sun sensitivity, so pair it with daytime sun protection. Not "
            "suitable for everyone — ask a professional whether it fits you, "
            "particularly if you are pregnant or breastfeeding."
        ),
    ),
    "salicylic_acid": Ingredient(
        key="salicylic_acid",
        name="Salicylic acid (BHA)",
        focus=(MetricKey.pores, MetricKey.texture),
        slot="evening",
        summary=(
            "An oil-soluble exfoliant used where pores look prominent and the surface "
            "feels uneven, since it works inside the pore opening."
        ),
        caution="Two or three times a week is plenty; more can leave skin looking dry.",
    ),
    "aha": Ingredient(
        key="aha",
        name="Lactic or glycolic acid (AHA)",
        focus=(MetricKey.texture, MetricKey.pigmentation),
        slot="evening",
        summary=(
            "A surface exfoliant used in routines focused on smoothness and evenness. "
            "Lactic acid is the gentler of the two."
        ),
        caution="Do not combine with a retinoid on the same evening when starting out.",
    ),
    "barrier_moisturiser": Ingredient(
        key="barrier_moisturiser",
        name="Ceramide-based moisturiser",
        focus=(MetricKey.redness, MetricKey.texture),
        slot="either",
        summary=(
            "Supports the skin barrier, which is often where visible redness and a "
            "rough-looking surface come from together. A sensible base layer under "
            "any active ingredient."
        ),
    ),
    "hydrating_serum": Ingredient(
        key="hydrating_serum",
        name="Hyaluronic acid serum",
        focus=(MetricKey.texture, MetricKey.wrinkles),
        slot="either",
        summary=(
            "Draws water into the surface layers, which makes fine lines and rough "
            "texture look softer while it is in use."
        ),
    ),
    "gentle_cleanser": Ingredient(
        key="gentle_cleanser",
        name="Gentle, non-foaming cleanser",
        focus=(MetricKey.redness,),
        slot="either",
        summary=(
            "Where redness is the main finding, a milder cleanser is often the first "
            "change worth making, before adding anything active."
        ),
    ),
}


def for_metric(metric: MetricKey) -> list[Ingredient]:
    """Catalogue entries associated with `metric`, in catalogue order."""
    return [entry for entry in CATALOG.values() if metric in entry.focus]


def catalogue_strings() -> list[str]:
    """Every patient-visible string here, for the claims test to walk."""
    strings: list[str] = []
    for entry in CATALOG.values():
        strings.extend([entry.name, entry.summary])
        if entry.caution:
            strings.append(entry.caution)
    return strings
