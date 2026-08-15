"""Routine suggestions derived from measured scores."""

from app.recommendations.catalog import CATALOG, Ingredient, catalogue_strings, for_metric
from app.recommendations.rules import (
    FOCUS_THRESHOLD,
    MIN_CONFIDENCE_TO_ADVISE,
    Suggestion,
    SuggestionSet,
    build,
)

__all__ = [
    "CATALOG",
    "FOCUS_THRESHOLD",
    "MIN_CONFIDENCE_TO_ADVISE",
    "Ingredient",
    "Suggestion",
    "SuggestionSet",
    "build",
    "catalogue_strings",
    "for_metric",
]
