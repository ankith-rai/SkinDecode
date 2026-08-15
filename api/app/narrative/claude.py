"""Claude-backed narrative provider (opt-in).

Guardrails, in order of application:

1. The model receives **only** the numbers, region names, and confidence — never the
   image, never patient identifiers, never clinical context.
2. The system prompt is `NARRATIVE_SYSTEM_RULES` from the claims file, so the
   constraints on generated text live beside the copy they govern.
3. Output is validated before it is persisted or displayed. Text containing
   clinical claim vocabulary is **rejected**, not sanitized — and the caller falls
   back to the deterministic template. A model that drifts produces safe fixed prose
   rather than an unsafe sentence in a patient record.

The model id is intentionally not hardcoded: set `ANTHROPIC_MODEL` explicitly.
Confirm the current id against the `claude-api` skill before enabling this provider.
"""

from __future__ import annotations

import json
from typing import Any

from app.compliance.claims import (
    NARRATIVE_SYSTEM_RULES,
    ClinicalClaimError,
    assert_no_clinical_claims,
)
from app.config import get_settings
from app.narrative.base import NarrativeInput, NarrativeOutput

PROVIDER_NAME = "claude"

MAX_TOKENS = 400
MAX_WORDS = 160


class ProviderUnavailable(Exception):
    """Raised when the Claude provider cannot be constructed or reached."""


class NarrativeValidationError(Exception):
    """Raised when generated text fails the claims check."""


class ClaudeNarrativeProvider:
    """Generates report prose from measured values via the Messages API."""

    name = PROVIDER_NAME

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.anthropic_api_key.strip():
            raise ProviderUnavailable("ANTHROPIC_API_KEY is not set.")
        if not settings.anthropic_model.strip():
            raise ProviderUnavailable(
                "ANTHROPIC_MODEL is not set. Confirm the current model id before "
                "enabling the Claude narrative provider."
            )

        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:
            raise ProviderUnavailable(
                'The anthropic package is not installed. Install with: pip install ".[claude]"'
            ) from exc

        self._model = settings.anthropic_model
        self._client = AsyncAnthropic(api_key=settings.anthropic_api_key)

    async def write(self, data: NarrativeInput) -> NarrativeOutput:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=MAX_TOKENS,
            system=NARRATIVE_SYSTEM_RULES,
            messages=[{"role": "user", "content": _build_prompt(data)}],
        )

        text = _extract_text(response).strip()
        if not text:
            raise NarrativeValidationError("Model returned no text.")

        word_count = len(text.split())
        if word_count > MAX_WORDS:
            raise NarrativeValidationError(
                f"Model returned {word_count} words, over the {MAX_WORDS} limit."
            )

        try:
            assert_no_clinical_claims(text, context="Claude narrative")
        except ClinicalClaimError as exc:
            # Rejected rather than edited: a model that produced one clinical claim
            # cannot be assumed safe after a find-and-replace.
            raise NarrativeValidationError(str(exc)) from exc

        return NarrativeOutput(text=text, provider=PROVIDER_NAME, model=self._model)


def _build_prompt(data: NarrativeInput) -> str:
    """Serialize the measurements — and nothing else — as the user message."""
    payload: dict[str, Any] = {
        "confidence": round(data.overall_confidence, 3),
        "photo_quality": data.confidence_band,
        "quality_issues": data.quality_hints,
        "metrics": [
            {
                "attribute": metric.label,
                "score_out_of_100": round(metric.score, 1),
                "confidence": round(metric.confidence, 3),
                "most_apparent_area": metric.strongest_region,
            }
            for metric in data.usable_metrics
        ],
    }
    if data.appearance_low is not None and data.appearance_high is not None:
        payload["appearance_range"] = [data.appearance_low, data.appearance_high]

    return (
        "Write the patient-facing summary for this cosmetic skin-appearance "
        "measurement. Higher scores mean a more even or smoother appearance in the "
        "photo. Use only these values:\n\n"
        f"{json.dumps(payload, indent=2)}"
    )


def _extract_text(response: Any) -> str:
    """Concatenate the text blocks of a Messages API response."""
    parts: list[str] = []
    for block in getattr(response, "content", []) or []:
        if getattr(block, "type", None) == "text":
            parts.append(str(getattr(block, "text", "")))
    return "".join(parts)
