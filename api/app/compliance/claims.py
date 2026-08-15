"""Single source of truth for every patient-facing claim, label, and disclaimer.

Why this file exists
--------------------
The wording a skin-analysis tool uses determines its regulatory exposure. Copy
that *measures cosmetic appearance* sits outside medical-device regimes; copy
that *detects conditions* or names dermatological diagnoses does not. Keeping all
of it here means counsel can review the app's claims by reading one file, and
`tests/test_claims.py` can mechanically enforce that diagnostic language never
reaches a patient.

Two categories of string
------------------------
`DISCLAIMERS`, and the *bodies* of `CONSENT_SECTIONS`, legitimately contain words
like "diagnosis" and "medical" because they use them in the negative ("this is not a
diagnosis"). Every *other* string — metric labels, findings, suggestions, capture
hints, and LLM narrative output — must contain no clinical claim vocabulary at all.
`finding_strings()` exposes exactly that second set for the test to walk, and
separate tests assert that the denials in the first set are still present.

Anything added here that a patient can read must keep that split intact.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

# Bump when patient-facing wording changes; stored on each report so historical
# records show the copy that was actually shown at the time.
CLAIMS_VERSION: Final = "1.0.0"


class MetricKey(StrEnum):
    pigmentation = "pigmentation"
    redness = "redness"
    texture = "texture"
    pores = "pores"
    wrinkles = "wrinkles"
    skin_age = "skin_age"


@dataclass(frozen=True, slots=True)
class MetricCopy:
    """Cosmetic-appearance framing for one measured attribute."""

    key: MetricKey
    label: str
    what_it_measures: str
    how_to_read: str


METRICS: Final[Mapping[MetricKey, MetricCopy]] = {
    MetricKey.pigmentation: MetricCopy(
        key=MetricKey.pigmentation,
        label="Tone evenness",
        what_it_measures=(
            "How uniform the skin's colour appears across each facial region, using "
            "standard colour measurements taken from the photo."
        ),
        how_to_read="Higher scores mean a more even appearance in this photo.",
    ),
    MetricKey.redness: MetricCopy(
        key=MetricKey.redness,
        label="Visible redness",
        what_it_measures=(
            "How much visible red tone appears in each region, from the balance of "
            "red and green colour channels."
        ),
        how_to_read="Higher scores mean less visible redness in this photo.",
    ),
    MetricKey.texture: MetricCopy(
        key=MetricKey.texture,
        label="Surface smoothness",
        what_it_measures=(
            "How smooth or uneven the skin surface looks, from fine local variation "
            "in brightness across the region."
        ),
        how_to_read="Higher scores mean a smoother appearance in this photo.",
    ),
    MetricKey.pores: MetricCopy(
        key=MetricKey.pores,
        label="Pore visibility",
        what_it_measures=(
            "How prominent pore openings appear, from the count and contrast of small "
            "round features in each region."
        ),
        how_to_read="Higher scores mean less prominent pores in this photo.",
    ),
    MetricKey.wrinkles: MetricCopy(
        key=MetricKey.wrinkles,
        label="Fine lines",
        what_it_measures=(
            "How visible fine lines and creases appear, from ridge-like patterns "
            "detected in each region."
        ),
        how_to_read="Higher scores mean fewer visible fine lines in this photo.",
    ),
    MetricKey.skin_age: MetricCopy(
        key=MetricKey.skin_age,
        label="Skin appearance range",
        what_it_measures=(
            "A cosmetic estimate combining smoothness, fine lines, and tone evenness "
            "into an approximate age range that skin with this appearance often falls in."
        ),
        how_to_read=(
            "This is a wide cosmetic estimate from one photo, not a measurement of "
            "your age or your health. Lighting and camera quality shift it noticeably."
        ),
    ),
}


@dataclass(frozen=True, slots=True)
class Disclaimers:
    """Strings that may reference medical concepts in order to disclaim them."""

    primary: str
    badge: str
    report_footer: str
    capture_notice: str
    low_confidence: str


DISCLAIMERS: Final = Disclaimers(
    primary=(
        "SkinSense AI measures how skin looks in a photograph. It is not a medical "
        "device, it does not provide a diagnosis, and it cannot identify or rule out "
        "any medical condition. Nothing here is a substitute for professional medical "
        "advice. If you have a concern about your skin or notice a change in it, "
        "please consult a qualified dermatologist or physician."
    ),
    badge="Cosmetic analysis — not a diagnosis",
    report_footer=(
        "This report describes the appearance of skin in a single photograph taken at "
        "one moment, under one set of lighting conditions. Results will vary between "
        "photos. It is intended to support a cosmetic consultation, not to replace "
        "clinical judgement, and it must not be used to make medical decisions."
    ),
    capture_notice=(
        "Your photograph will be analysed to produce a cosmetic skin-appearance "
        "report. It is encrypted before it is stored, and you can ask for it to be "
        "deleted at any time."
    ),
    low_confidence=(
        "The photo quality limits how reliable these measurements are. Consider "
        "retaking it in even, indirect light with the face square to the camera."
    ),
)


# Honest, specific statements of what this method cannot do. Surfaced in the UI
# rather than buried, because each one changes how a result should be read.
LIMITATIONS: Final[tuple[str, ...]] = (
    "Measurements come from one photograph. Lighting, camera, angle, and makeup all "
    "change the numbers, sometimes substantially.",
    "Scores describe appearance in that photo. They are not a measure of skin health.",
    "Colour-based measurements — tone evenness and visible redness — are measurably "
    "less reliable on deeper skin tones, because redness is harder to separate from "
    "baseline colour. Confidence is reduced accordingly and shown alongside the score.",
    "Comparisons over time are only meaningful when photos are taken in similar "
    "lighting, at a similar angle, and at a similar distance.",
    "The appearance range is a cosmetic estimate from a formula, not a trained "
    "prediction of age, and should be read as a wide band rather than a number.",
)


@dataclass(frozen=True, slots=True)
class ConfidenceBand:
    key: str
    label: str
    guidance: str


CONFIDENCE_BANDS: Final[tuple[ConfidenceBand, ...]] = (
    ConfidenceBand(
        key="high",
        label="Good photo quality",
        guidance="Lighting, sharpness, and framing support a reliable comparison.",
    ),
    ConfidenceBand(
        key="moderate",
        label="Usable photo quality",
        guidance="Readable, though some measurements may shift on a retake.",
    ),
    ConfidenceBand(
        key="low",
        label="Limited photo quality",
        guidance="Treat these numbers as rough. A retake is likely to change them.",
    ),
)

CONFIDENCE_HIGH_THRESHOLD: Final = 0.75
CONFIDENCE_MODERATE_THRESHOLD: Final = 0.45


def confidence_band(confidence: float) -> ConfidenceBand:
    """Map a 0-1 confidence value onto its patient-facing band."""
    if confidence >= CONFIDENCE_HIGH_THRESHOLD:
        return CONFIDENCE_BANDS[0]
    if confidence >= CONFIDENCE_MODERATE_THRESHOLD:
        return CONFIDENCE_BANDS[1]
    return CONFIDENCE_BANDS[2]


# ───────────────────────────────── consent ─────────────────────────────────

CONSENT_VERSION: Final = "1.0.0"


class ConsentScope(StrEnum):
    """Independently grantable permissions. Analysis is required; storage is not."""

    analysis = "analysis"
    photo_storage = "photo_storage"
    progress_tracking = "progress_tracking"


@dataclass(frozen=True, slots=True)
class ConsentSection:
    scope: ConsentScope
    title: str
    body: str
    required: bool


CONSENT_SECTIONS: Final[tuple[ConsentSection, ...]] = (
    ConsentSection(
        scope=ConsentScope.analysis,
        title="Analyse my photo",
        body=(
            "I agree to have a photograph of my face analysed to produce a cosmetic "
            "skin-appearance report. I understand this is not a medical diagnosis and "
            "does not identify or rule out any medical condition."
        ),
        required=True,
    ),
    ConsentSection(
        scope=ConsentScope.photo_storage,
        title="Store my photo",
        body=(
            "I agree that my photograph may be kept, encrypted, so it can be compared "
            "with future photos. I understand I can ask for it to be deleted at any "
            "time, and that declining this still lets me receive a report today."
        ),
        required=False,
    ),
    ConsentSection(
        scope=ConsentScope.progress_tracking,
        title="Track my results over time",
        body=(
            "I agree that my scores may be kept so the clinic can show how my skin's "
            "appearance changes between visits."
        ),
        required=False,
    ),
)

WITHDRAWAL_NOTICE: Final = (
    "You can withdraw any of these permissions at any time. Withdrawing stops future "
    "analysis and, on request, deletes the photographs and scores already held."
)


# ───────────────────────────── capture hints ───────────────────────────────

# Actionable guidance shown when a measured quality signal is poor. Keyed by the
# signal name `analysis.quality` reports, so the pipeline never carries copy.
CAPTURE_HINTS: Final[Mapping[str, str]] = {
    "sharpness": "The photo looks soft. Hold the camera still and tap to focus on the face.",
    "exposure_low": "The photo is dark. Move to brighter, indirect light.",
    "exposure_high": "The photo is very bright. Move out of direct light or turn the flash off.",
    "clipping": (
        "Parts of the face are pure white or pure black, so detail there cannot be "
        "measured. Softer, more even light will help."
    ),
    "uniformity": (
        "One side of the face is lit more than the other. Face a window or a lamp "
        "straight on rather than from the side."
    ),
    "pose": "The face is turned or tilted. Look straight at the camera, square on.",
    "resolution": "The face is small in the frame. Move closer, or fill more of the frame.",
    "coverage": (
        "Much of the face could not be measured — hair, glasses, or shadow may be "
        "covering it. Clear the face and retake."
    ),
}


# ───────────────────────── narrative guardrails ────────────────────────────

# Given to the LLM narrative provider. Kept here so the constraints on generated
# text are reviewed alongside the copy they govern.
NARRATIVE_SYSTEM_RULES: Final = """\
You write short, plain-language summaries of cosmetic skin-appearance measurements \
for an aesthetic clinic.

You will receive only numeric scores and region names. Follow these rules exactly:

1. Describe only what the supplied numbers say. Never introduce a finding, region, \
or observation that is not in the input.
2. Never name, suggest, or imply any medical condition, disease, or diagnosis. Never \
use the words diagnose, diagnosis, disease, disorder, lesion, or the name of any \
dermatological or medical condition.
3. Never claim a result is medically significant, and never advise for or against \
any medical care.
4. Describe appearance in a photograph, not the state of a person's skin or health. \
Prefer "appears" and "in this photo" over definite statements.
5. When confidence is low, say plainly that the photo quality limits what can be read \
from it.
6. Do not promise outcomes, timelines, or improvement from any product or routine.
7. Stay under 130 words, neutral and non-alarming in tone. Do not flatter or alarm.
"""


# ─────────────────────── mechanical claim enforcement ──────────────────────

# Vocabulary that must never appear in a finding, label, suggestion, or generated
# narrative. Named conditions are included deliberately: naming one is the line
# between describing appearance and asserting a diagnosis.
FORBIDDEN_TERMS: Final[tuple[str, ...]] = (
    # diagnostic acts
    "diagnos",
    "prognos",
    "prescrib",
    "prescription",
    # disease framing
    "disease",
    "disorder",
    "patholog",
    "lesion",
    "malignan",
    "benign",
    "tumor",
    "tumour",
    "carcinoma",
    "melanoma",
    "cancer",
    "biopsy",
    # named dermatological conditions
    "acne",
    "rosacea",
    "eczema",
    "psoriasis",
    "dermatitis",
    "melasma",
    "vitiligo",
    "keratosis",
    "folliculitis",
    "hyperpigmentation disorder",
    # outcome and efficacy claims
    "cure",
    "cures",
    "heals",
    "clinically proven",
    "medically proven",
    "guaranteed",
    "will improve",
    "eliminates",
)


class ClinicalClaimError(ValueError):
    """Raised when text intended for a patient contains clinical claim language."""


def find_forbidden_terms(text: str) -> list[str]:
    """Return every forbidden term present in `text`, matched case-insensitively."""
    lowered = text.lower()
    return [term for term in FORBIDDEN_TERMS if term in lowered]


def assert_no_clinical_claims(text: str, *, context: str = "text") -> None:
    """Raise if `text` contains forbidden vocabulary.

    Applied to generated narrative before it is persisted or displayed, so a model
    that drifts into diagnostic language fails closed instead of reaching a patient.
    """
    found = find_forbidden_terms(text)
    if found:
        raise ClinicalClaimError(
            f"{context} contains clinical claim language: {', '.join(sorted(set(found)))}"
        )


def finding_strings() -> list[str]:
    """Every patient-facing string that must be free of clinical claim language.

    Excludes `DISCLAIMERS`, which reference medical concepts in order to deny them.
    `tests/test_claims.py` walks this list.
    """
    strings: list[str] = []
    for copy in METRICS.values():
        strings.extend([copy.label, copy.what_it_measures, copy.how_to_read])
    for band in CONFIDENCE_BANDS:
        strings.extend([band.label, band.guidance])
    for section in CONSENT_SECTIONS:
        # Titles only. Consent *bodies*, like the disclaimers, must be free to name
        # medical concepts in order to deny them — the analysis consent says outright
        # that this is "not a medical diagnosis". `tests/test_claims.py` asserts that
        # denial is present instead of forbidding the vocabulary.
        strings.append(section.title)
    strings.extend(CAPTURE_HINTS.values())
    strings.extend(LIMITATIONS)
    strings.append(WITHDRAWAL_NOTICE)
    return strings


def summarize_limitations(limit: int | None = None) -> Iterable[str]:
    """Limitations, optionally truncated for compact UI surfaces."""
    return LIMITATIONS if limit is None else LIMITATIONS[:limit]
