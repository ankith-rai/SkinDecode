"""The claims guarantee, enforced mechanically.

If this file fails, patient-facing copy has drifted toward clinical language. The fix
is the wording, not the test.
"""

from __future__ import annotations

import pytest

from app.compliance.claims import (
    CONSENT_SECTIONS,
    DISCLAIMERS,
    FORBIDDEN_TERMS,
    LIMITATIONS,
    METRICS,
    ClinicalClaimError,
    ConsentScope,
    MetricKey,
    assert_no_clinical_claims,
    confidence_band,
    find_forbidden_terms,
    finding_strings,
)
from app.narrative.template import TemplateNarrativeProvider
from app.recommendations.catalog import catalogue_strings


@pytest.mark.parametrize("text", finding_strings())
def test_finding_strings_contain_no_clinical_language(text: str) -> None:
    """Every metric label, hint, limitation, and consent string stays cosmetic."""
    assert find_forbidden_terms(text) == [], text


@pytest.mark.parametrize("text", catalogue_strings())
def test_ingredient_copy_contains_no_clinical_language(text: str) -> None:
    """Ingredient descriptions must not name conditions or promise outcomes."""
    assert find_forbidden_terms(text) == [], text


def test_disclaimers_deny_rather_than_avoid() -> None:
    """Disclaimers are a place 'diagnosis' may appear — in the negative.

    Asserting the denial is present, rather than merely exempting these strings from
    the vocabulary check, stops a well-meaning edit from removing the denial along
    with the word.
    """
    primary = DISCLAIMERS.primary.lower()
    assert "does not provide a diagnosis" in primary
    assert "not a medical device" in primary
    assert "dermatologist" in primary
    assert "not a diagnosis" in DISCLAIMERS.badge.lower()


def test_analysis_consent_states_it_is_not_a_diagnosis() -> None:
    """The consent a patient actually agrees to must carry the denial itself.

    Consent bodies are exempt from the vocabulary check for this reason, so the
    exemption has to be paid for with a positive assertion.
    """
    analysis = next(
        section for section in CONSENT_SECTIONS if section.scope is ConsentScope.analysis
    )
    body = analysis.body.lower()
    assert "not a medical diagnosis" in body
    assert "does not identify or rule out" in body


def test_every_metric_has_complete_copy() -> None:
    """No metric may ship without its label, explanation, and reading guidance."""
    for key in MetricKey:
        copy = METRICS[key]
        assert copy.label
        assert copy.what_it_measures
        assert copy.how_to_read


def test_appearance_range_copy_states_it_is_not_age() -> None:
    """The derived estimate must never read as a measurement of the person's age."""
    guidance = METRICS[MetricKey.skin_age].how_to_read.lower()
    assert "not a measurement of" in guidance
    assert "estimate" in METRICS[MetricKey.skin_age].what_it_measures.lower()


def test_limitations_name_the_skin_tone_limitation() -> None:
    """The fairness limitation must be stated, not quietly handled in code."""
    combined = " ".join(LIMITATIONS).lower()
    assert "deeper skin tones" in combined
    assert "less reliable" in combined


def test_required_consent_covers_analysis() -> None:
    required = {section.scope for section in CONSENT_SECTIONS if section.required}
    assert ConsentScope.analysis in required
    # Storing the photo must remain optional, or declining it would block analysis.
    assert ConsentScope.photo_storage not in required


def test_assert_no_clinical_claims_rejects_diagnostic_text() -> None:
    with pytest.raises(ClinicalClaimError):
        assert_no_clinical_claims("This looks like rosacea and should be treated.")


def test_assert_no_clinical_claims_allows_cosmetic_text() -> None:
    assert_no_clinical_claims("Tone appears even across the cheeks in this photo.")


@pytest.mark.parametrize("term", FORBIDDEN_TERMS)
def test_forbidden_terms_are_detected(term: str) -> None:
    """Each entry actually triggers detection, including mid-sentence and capitalised."""
    assert find_forbidden_terms(f"Some text mentioning {term.upper()} here.")


def test_confidence_bands_cover_the_full_range() -> None:
    assert confidence_band(1.0).key == "high"
    assert confidence_band(0.6).key == "moderate"
    assert confidence_band(0.0).key == "low"


async def test_template_narrative_passes_its_own_claims_check() -> None:
    """The default provider's output is checked, not assumed safe."""
    from app.narrative.base import MetricNarrative, NarrativeInput

    data = NarrativeInput(
        metrics=[
            MetricNarrative(
                key="texture",
                label="Surface smoothness",
                score=38.0,
                confidence=0.8,
                strongest_region="forehead",
            ),
            MetricNarrative(
                key="redness",
                label="Visible redness",
                score=82.0,
                confidence=0.7,
                strongest_region="cheek_left",
            ),
        ],
        overall_confidence=0.72,
        confidence_band="moderate",
        appearance_low=31,
        appearance_high=39,
        quality_hints=[],
    )

    output = await TemplateNarrativeProvider().write(data)
    assert find_forbidden_terms(output.text) == []
    assert output.provider == "template"
    # The weakest metric should be the one named as most apparent.
    assert "Surface smoothness" in output.text
