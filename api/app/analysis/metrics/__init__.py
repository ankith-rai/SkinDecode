"""Metric implementations.

Each colour/texture metric module exposes `measure(features, regions)` returning
`RawMeasurement` values in its own physical units. `skin_age` is the exception: it
is derived from the other metrics' scores rather than measured from the image, and
exposes `estimate(scores, confidence)` instead.
"""

from app.analysis.metrics import pigmentation, pores, skin_age, texture, wrinkles
from app.analysis.metrics.base import (
    ImageFeatures,
    RawMeasurement,
    build_features,
    robust_std,
)

__all__ = [
    "ImageFeatures",
    "RawMeasurement",
    "build_features",
    "pigmentation",
    "pores",
    "robust_std",
    "skin_age",
    "texture",
    "wrinkles",
]
