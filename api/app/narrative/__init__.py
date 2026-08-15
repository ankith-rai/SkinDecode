"""Report narrative generation.

`compose()` is the only entry point callers need. It selects the configured
provider and, if that provider fails for any reason — missing key, network error,
or output that fails the claims check — falls back to the deterministic template.

Falling back rather than failing is the right trade here: a report must still be
produced, and the template's prose is safe by construction. The provider that
actually ran is recorded on the report, so a silent downgrade is still visible.
"""

from __future__ import annotations

import logging

from app.config import NarrativeProvider as ProviderChoice
from app.config import get_settings
from app.narrative.base import (
    MetricNarrative,
    NarrativeInput,
    NarrativeOutput,
    NarrativeProvider,
    humanize_region,
)
from app.narrative.template import TemplateNarrativeProvider

logger = logging.getLogger(__name__)

__all__ = [
    "MetricNarrative",
    "NarrativeInput",
    "NarrativeOutput",
    "NarrativeProvider",
    "TemplateNarrativeProvider",
    "compose",
    "humanize_region",
    "resolve_provider",
]


def resolve_provider() -> NarrativeProvider:
    """Build the configured provider, or the template if Claude is unavailable."""
    settings = get_settings()
    if settings.resolved_narrative_provider is not ProviderChoice.claude:
        return TemplateNarrativeProvider()

    from app.narrative.claude import ClaudeNarrativeProvider, ProviderUnavailable

    try:
        return ClaudeNarrativeProvider()
    except ProviderUnavailable as exc:
        logger.warning("Claude narrative unavailable, using template instead: %s", exc)
        return TemplateNarrativeProvider()


async def compose(data: NarrativeInput) -> NarrativeOutput:
    """Generate the narrative, falling back to the template on any failure."""
    provider = resolve_provider()
    if isinstance(provider, TemplateNarrativeProvider):
        return await provider.write(data)

    try:
        return await provider.write(data)
    except Exception as exc:  # noqa: BLE001 - any provider failure must degrade safely
        logger.warning(
            "Narrative provider %r failed, falling back to template: %s",
            getattr(provider, "name", "unknown"),
            exc,
        )
        return await TemplateNarrativeProvider().write(data)
