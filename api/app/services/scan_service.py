"""Scan orchestration: intake, analysis, persistence, and report generation.

Consent is enforced here, not in the UI, so no client bug or direct API call can
bypass it. Two scopes matter:

* `analysis` is required. Without it the request is refused outright.
* `photo_storage` decides whether anything visual is *kept*. Without it the photo is
  analysed in memory and discarded, and the heatmap overlays are not persisted
  either — an overlay is still a picture of someone's face, so retaining one would
  quietly defeat the patient's choice. Scores and narrative are still produced.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import numpy as np
from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.analysis.pipeline import (
    AnalysisResult,
    NoFaceDetected,
    ScoredMeasurement,
    analyze_async,
)
from app.analysis.regions import OVERALL_REGION
from app.compliance.claims import (
    CLAIMS_VERSION,
    METRICS,
    ConsentScope,
    MetricKey,
    confidence_band,
)
from app.imaging.intake import NORMALIZED_CONTENT_TYPE, ImageRejected, normalize_upload
from app.models import (
    AuditAction,
    Consent,
    Overlay,
    Patient,
    Report,
    Scan,
    ScanMetric,
    ScanStatus,
    Staff,
)
from app.narrative import MetricNarrative, NarrativeInput, compose
from app.recommendations import rules
from app.security.crypto import seal
from app.services import audit, consent_service
from app.storage.base import ObjectStore, original_image_key, overlay_key
from app.storage.s3 import get_object_store

# Overlays are stored as ciphertext; the plaintext type is recorded separately.
_ENCRYPTED_CONTENT_TYPE = "application/octet-stream"
_OVERLAY_PLAINTEXT_TYPE = "image/png"


class ScanRejected(Exception):
    """The upload cannot be analysed. `reason` is safe to show a user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


async def create_scan(
    session: AsyncSession,
    *,
    patient: Patient,
    staff: Staff,
    image_bytes: bytes,
    request: Request | None = None,
    store: ObjectStore | None = None,
) -> tuple[Scan, Report]:
    """Analyse an upload and persist the scan and its report."""
    consent = await consent_service.require_scope(
        session, patient.id, ConsentScope.analysis
    )
    store_photo = consent.allows(ConsentScope.photo_storage)
    object_store = store or get_object_store()

    try:
        normalized = normalize_upload(image_bytes)
    except ImageRejected as exc:
        await _record_rejection(
            session, patient=patient, staff=staff, reason=exc.reason, request=request
        )
        raise ScanRejected(exc.reason) from exc

    try:
        result = await analyze_async(normalized, fitzpatrick=patient.fitzpatrick_type)
    except NoFaceDetected as exc:
        reason = "No face could be found in this photo. Please retake it face-on."
        await _record_rejection(
            session, patient=patient, staff=staff, reason=reason, request=request
        )
        raise ScanRejected(reason) from exc

    captured_at = datetime.now(UTC)
    scan = Scan(
        patient_id=patient.id,
        staff_id=staff.id,
        consent_id=consent.id,
        status=ScanStatus.complete,
        captured_at=captured_at,
        quality=result.quality.as_json(),
        overall_confidence=result.overall_confidence,
        landmark_backend=result.landmark_backend,
        calibration_tone=result.fitzpatrick,
        pipeline_version=result.pipeline_version,
        claims_version=CLAIMS_VERSION,
        image_retained=store_photo,
    )
    session.add(scan)
    await session.flush()  # assigns scan.id, needed for storage keys

    if store_photo:
        await _store_original(object_store, scan, patient, normalized.jpeg_bytes, consent)
        await _store_overlays(session, object_store, scan, patient, result)

    _persist_metrics(session, scan, result)
    report = await _generate_report(session, scan, result)

    # Re-query with explicit eager loading, rather than relying on `refresh` or on the
    # relationship's own `lazy="selectin"`.
    #
    # `selectin` only applies when an object arrives via a query; this scan was
    # constructed here, so its collections are unloaded and the synchronous presenter
    # would trigger a lazy load with no greenlet context. An explicit `selectinload`
    # leaves no doubt about what is populated by the time the response is built.
    await session.flush()
    scan = await _reload_for_response(session, scan.id)

    await audit.record(
        session,
        action=AuditAction.scan_create,
        actor_staff_id=staff.id,
        entity_type="scan",
        entity_id=scan.id,
        patient_id=patient.id,
        request=request,
        detail={
            "image_retained": store_photo,
            "landmark_backend": result.landmark_backend,
            "confidence": round(result.overall_confidence, 3),
            "overlays_stored": len(result.overlays) if store_photo else 0,
        },
    )
    return scan, report


# ─────────────────────────────── persistence ───────────────────────────────


async def _store_original(
    store: ObjectStore,
    scan: Scan,
    patient: Patient,
    jpeg_bytes: bytes,
    consent: Consent,
) -> None:
    key = original_image_key(patient.id, scan.id)
    sealed = seal(jpeg_bytes, aad=key)
    await store.put(key, sealed.ciphertext, content_type=_ENCRYPTED_CONTENT_TYPE)

    scan.storage_key = key
    scan.wrapped_key = sealed.wrapped_key
    scan.nonce = sealed.nonce
    scan.sha256 = sealed.sha256
    scan.size_bytes = sealed.size_bytes
    scan.content_type = NORMALIZED_CONTENT_TYPE
    scan.retention_expires_at = scan.captured_at + timedelta(days=consent.retention_days)


async def _store_overlays(
    session: AsyncSession,
    store: ObjectStore,
    scan: Scan,
    patient: Patient,
    result: AnalysisResult,
) -> None:
    """Encrypt and store each overlay, inserting rows via the session.

    Deliberately `session.add` rather than `scan.overlays.append`. Appending has to
    *read* the collection first, and on an already-flushed object that read is a lazy
    load — which raises MissingGreenlet from this async context. Persistence never
    touches the collections; the response is built from `_reload_for_response`, which
    loads them explicitly.
    """
    for metric, png in result.overlays.items():
        key = overlay_key(patient.id, scan.id, str(metric))
        sealed = seal(png, aad=key)
        await store.put(key, sealed.ciphertext, content_type=_ENCRYPTED_CONTENT_TYPE)
        session.add(
            Overlay(
                scan_id=scan.id,
                metric=metric,
                storage_key=key,
                wrapped_key=sealed.wrapped_key,
                nonce=sealed.nonce,
                sha256=sealed.sha256,
                size_bytes=sealed.size_bytes,
                content_type=_OVERLAY_PLAINTEXT_TYPE,
            )
        )


def _persist_metrics(session: AsyncSession, scan: Scan, result: AnalysisResult) -> None:
    """Insert one row per region measurement, plus an aggregate row per metric.

    Uses `session.add` for the same reason as overlays above: appending to
    `scan.metrics` would lazy-load the collection and fail.
    """
    for measurement in result.all_measurements():
        if not np.isfinite(measurement.score):
            # Nothing usable was measured; omit rather than store a placeholder.
            continue
        session.add(
            ScanMetric(
                scan_id=scan.id,
                metric=measurement.metric,
                region=measurement.region,
                raw_value=(
                    float(measurement.raw_value)
                    if np.isfinite(measurement.raw_value)
                    else None
                ),
                normalized_score=float(measurement.score),
                confidence=float(measurement.confidence),
            )
        )

    appearance = result.appearance_range
    if appearance is not None:
        # The derived range reuses the metric table: centre as the score, the band
        # in range_low/high, and the composite load as the raw value.
        session.add(
            ScanMetric(
                scan_id=scan.id,
                metric=MetricKey.skin_age,
                region=OVERALL_REGION,
                raw_value=appearance.appearance_load,
                normalized_score=appearance.centre,
                confidence=appearance.confidence,
                range_low=appearance.low,
                range_high=appearance.high,
            )
        )


async def _generate_report(
    session: AsyncSession, scan: Scan, result: AnalysisResult
) -> Report:
    narrative_input = _build_narrative_input(result)
    narrative = await compose(narrative_input)

    suggestion_set = rules.build(
        {
            metric: (summary.score, summary.confidence)
            for metric, summary in result.summaries.items()
            if np.isfinite(summary.score)
        }
    )

    report = Report(
        scan_id=scan.id,
        narrative_provider=narrative.provider,
        narrative_model=narrative.model,
        narrative_text=narrative.text,
        suggestions=suggestion_set.to_json(),
        claims_version=CLAIMS_VERSION,
        generated_at=datetime.now(UTC),
    )
    session.add(report)
    await session.flush()
    return report


def _build_narrative_input(result: AnalysisResult) -> NarrativeInput:
    metrics: list[MetricNarrative] = []
    for metric, summary in result.summaries.items():
        if not np.isfinite(summary.score):
            continue
        metrics.append(
            MetricNarrative(
                key=str(metric),
                label=METRICS[metric].label,
                score=summary.score,
                confidence=summary.confidence,
                strongest_region=_most_apparent_region(summary.regions),
            )
        )

    appearance = result.appearance_range
    return NarrativeInput(
        metrics=metrics,
        overall_confidence=result.overall_confidence,
        confidence_band=confidence_band(result.overall_confidence).key,
        appearance_low=int(appearance.low) if appearance else None,
        appearance_high=int(appearance.high) if appearance else None,
        quality_hints=list(result.quality.hints),
    )


def _most_apparent_region(regions: list[ScoredMeasurement]) -> str | None:
    """Region where a metric shows most strongly — its lowest-scoring region."""
    usable = [
        region
        for region in regions
        if np.isfinite(region.score) and region.confidence > 0 and region.region != OVERALL_REGION
    ]
    if not usable:
        return None
    return min(usable, key=lambda region: region.score).region


async def _reload_for_response(session: AsyncSession, scan_id: uuid.UUID) -> Scan:
    """Fetch a scan with every collection the presenter reads already loaded."""
    result = await session.execute(
        select(Scan)
        .options(selectinload(Scan.metrics), selectinload(Scan.overlays))
        .where(Scan.id == scan_id)
    )
    return result.scalar_one()


async def _record_rejection(
    session: AsyncSession,
    *,
    patient: Patient,
    staff: Staff,
    reason: str,
    request: Request | None,
) -> uuid.UUID:
    """Persist a rejected scan so refused uploads still leave an audit trail."""
    scan = Scan(
        patient_id=patient.id,
        staff_id=staff.id,
        status=ScanStatus.rejected,
        rejection_reason=reason[:300],
        captured_at=datetime.now(UTC),
        image_retained=False,
        quality={},
    )
    session.add(scan)
    await session.flush()

    await audit.record(
        session,
        action=AuditAction.scan_rejected,
        actor_staff_id=staff.id,
        entity_type="scan",
        entity_id=scan.id,
        patient_id=patient.id,
        request=request,
        succeeded=False,
        detail={"reason": reason},
    )
    return scan.id
