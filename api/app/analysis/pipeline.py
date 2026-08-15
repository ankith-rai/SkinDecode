"""Analysis pipeline orchestrator.

Order of operations, and why:

1. **Detect the face** on the sanitized image. No face means the upload is rejected
   rather than analysed — a photo of a wall must not produce a skin report.
2. **Normalise the face scale.** The image is resized so interocular distance is a
   fixed number of pixels, which makes every scale-dependent measurement (pore
   size, line width, texture band) resolution-independent, bounds the cost of the
   expensive filters, and keeps golden tests stable. Faces smaller than the target
   are never upscaled — that would invent detail that was not captured. The
   resolution quality signal accounts for them instead.
3. **Assess quality** and derive the scan's confidence, before any score exists, so
   confidence can never be back-fitted to the results.
4. **Estimate skin tone** from median ITA° when no Fitzpatrick type was recorded,
   for calibration and for the colour-metric confidence factor.
5. **Measure, score, aggregate.** Raw physical values are kept alongside scores.
6. **Derive the appearance range** from the scores, and render overlays.

The whole pipeline is deterministic: the same bytes in produce the same numbers out,
which is what makes progress tracking meaningful and golden tests possible.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Final

import cv2
import numpy as np

from app.analysis import calibration, overlays as overlays_module, quality
from app.analysis.landmarks import FaceAnchors, backend_status, detect_face, scale_anchors
from app.analysis.metrics import pigmentation, pores, redness, skin_age, texture, wrinkles
from app.analysis.metrics.base import ImageFeatures, build_features
from app.analysis.metrics.skin_age import AppearanceRange
from app.analysis.regions import (
    OVERALL_REGION,
    RegionMask,
    RegionName,
    build_regions,
    face_skin_mask,
)
from app.compliance.claims import MetricKey
from app.imaging.intake import NormalizedImage

PIPELINE_VERSION: Final = "1.0.0"

# Face scale every image is normalised to, in pixels of interocular distance.
ANALYSIS_INTEROCULAR_PX: Final = 260.0

# Metrics measured directly from the image, in report order.
MEASURED_METRICS: Final[tuple[MetricKey, ...]] = (
    MetricKey.pigmentation,
    MetricKey.redness,
    MetricKey.texture,
    MetricKey.pores,
    MetricKey.wrinkles,
)

_MEASURE_FUNCTIONS = {
    MetricKey.pigmentation: pigmentation.measure,
    MetricKey.redness: redness.measure,
    MetricKey.texture: texture.measure,
    MetricKey.pores: pores.measure,
    MetricKey.wrinkles: wrinkles.measure,
}


class NoFaceDetected(Exception):
    """Raised when no face could be located in an otherwise usable image."""


class FaceDetectionUnavailable(Exception):
    """Raised when no detection backend is usable on this server.

    Kept separate from `NoFaceDetected` because the two need opposite responses. A
    missing face is the photograph's problem and the user should retake it; an
    unusable backend is the server's problem and retaking will never help. Reporting
    the second as the first sends people to re-photograph a patient repeatedly for a
    fault they cannot fix.
    """


@dataclass(frozen=True, slots=True)
class ScoredMeasurement:
    """One region's measurement, with its score and its own confidence."""

    metric: MetricKey
    region: str
    raw_value: float
    score: float
    confidence: float


@dataclass(frozen=True, slots=True)
class MetricSummary:
    """A metric's whole-face score plus the per-region detail behind it."""

    metric: MetricKey
    score: float
    confidence: float
    regions: list[ScoredMeasurement] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class AnalysisResult:
    quality: quality.QualityAssessment
    summaries: dict[MetricKey, MetricSummary]
    appearance_range: AppearanceRange | None
    overlays: dict[MetricKey, bytes]
    landmark_backend: str
    fitzpatrick: int | None
    overall_confidence: float
    pipeline_version: str = PIPELINE_VERSION

    def all_measurements(self) -> list[ScoredMeasurement]:
        """Every per-region measurement, plus one `overall` row per metric."""
        rows: list[ScoredMeasurement] = []
        for summary in self.summaries.values():
            rows.extend(summary.regions)
            rows.append(
                ScoredMeasurement(
                    metric=summary.metric,
                    region=OVERALL_REGION,
                    raw_value=float("nan"),
                    score=summary.score,
                    confidence=summary.confidence,
                )
            )
        return rows


def analyze(
    image: NormalizedImage,
    *,
    fitzpatrick: int | None = None,
    with_overlays: bool = True,
) -> AnalysisResult:
    """Run the full pipeline. Raises `NoFaceDetected` if there is no face."""
    anchors = detect_face(image.rgb)
    if anchors is None:
        # Distinguish "this photo has no face" from "this server cannot detect faces"
        # before blaming the photograph.
        status = backend_status()
        if not status["mediapipe_usable"] and not status["cascade_usable"]:
            raise FaceDetectionUnavailable(
                "No face-detection backend is usable on this server. "
                f"MediaPipe: {status['mediapipe_error'] or 'unusable'}. "
                f"OpenCV cascade: {'usable' if status['cascade_usable'] else 'unavailable'}."
            )
        raise NoFaceDetected("No face could be found in this photo.")

    original_interocular = anchors.interocular_distance
    rgb, anchors = _normalise_scale(image.rgb, anchors, original_interocular)

    features = build_features(rgb, scale=anchors.interocular_distance)
    regions = build_regions(rgb, anchors)
    skin_mask = face_skin_mask(regions)

    assessment = quality.assess(
        rgb, anchors, regions, original_interocular_px=original_interocular
    )

    resolved_tone = fitzpatrick or calibration.fitzpatrick_from_ita(
        pigmentation.estimate_ita(features, skin_mask)
    )

    # Scan-level confidence: photo quality, discounted by how well the face geometry
    # could be established. Per-metric confidence discounts this further.
    scan_confidence = float(
        np.clip(assessment.confidence * anchors.confidence_factor, 0.0, 1.0)
    )

    summaries = _score_metrics(
        features=features,
        regions=regions,
        quality_confidence=assessment.confidence,
        backend_factor=anchors.confidence_factor,
        fitzpatrick=resolved_tone,
    )

    appearance = skin_age.estimate(
        {metric: summary.score for metric, summary in summaries.items()},
        confidence=scan_confidence,
    )

    rendered: dict[MetricKey, bytes] = {}
    if with_overlays:
        rendered = overlays_module.build_overlays(features, skin_mask)

    return AnalysisResult(
        quality=assessment,
        summaries=summaries,
        appearance_range=appearance,
        overlays=rendered,
        landmark_backend=anchors.backend,
        fitzpatrick=resolved_tone,
        overall_confidence=scan_confidence,
    )


async def analyze_async(
    image: NormalizedImage,
    *,
    fitzpatrick: int | None = None,
    with_overlays: bool = True,
) -> AnalysisResult:
    """Run `analyze` off the event loop — the filters are CPU-bound."""
    return await asyncio.to_thread(
        analyze, image, fitzpatrick=fitzpatrick, with_overlays=with_overlays
    )


# ──────────────────────────────── internals ────────────────────────────────


def _normalise_scale(
    rgb: np.ndarray, anchors: FaceAnchors, interocular: float
) -> tuple[np.ndarray, FaceAnchors]:
    """Resize so the face sits at the standard analysis scale.

    Only ever downscales: enlarging a small face would fabricate detail the camera
    never recorded.
    """
    if interocular <= 0:  # pragma: no cover - guarded by detection
        return rgb, anchors

    factor = min(1.0, ANALYSIS_INTEROCULAR_PX / interocular)
    if factor >= 0.999:
        return rgb, anchors

    height, width = rgb.shape[:2]
    target = (max(1, int(round(width * factor))), max(1, int(round(height * factor))))
    resized = cv2.resize(rgb, target, interpolation=cv2.INTER_AREA)
    return resized, scale_anchors(anchors, factor)


def _score_metrics(
    *,
    features: ImageFeatures,
    regions: dict[RegionName, RegionMask],
    quality_confidence: float,
    backend_factor: float,
    fitzpatrick: int | None,
) -> dict[MetricKey, MetricSummary]:
    """Measure every metric, score each region, and aggregate per metric."""
    summaries: dict[MetricKey, MetricSummary] = {}
    for metric in MEASURED_METRICS:
        raw = calibration.valid_measurements(_MEASURE_FUNCTIONS[metric](features, regions))
        scored = [
            ScoredMeasurement(
                metric=metric,
                region=measurement.region,
                raw_value=measurement.raw_value,
                score=calibration.normalize(metric, measurement.raw_value),
                confidence=calibration.measurement_confidence(
                    metric=metric,
                    quality_confidence=quality_confidence,
                    coverage=measurement.coverage,
                    backend_factor=backend_factor,
                    fitzpatrick=fitzpatrick,
                ),
            )
            for measurement in raw
        ]

        overall_score, overall_confidence = calibration.aggregate_score(
            [(item.score, item.confidence) for item in scored]
        )
        summaries[metric] = MetricSummary(
            metric=metric,
            score=overall_score,
            confidence=overall_confidence,
            regions=scored,
        )
    return summaries
