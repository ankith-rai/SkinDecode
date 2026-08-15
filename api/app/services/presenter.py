"""Building API responses from persisted models.

Kept separate from the routers so the shape of a report is defined in one place, and
so the mandatory context — disclaimer, limitations, confidence band — is attached
centrally rather than remembered at each endpoint.
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from app.analysis.calibration import scale_unit
from app.analysis.regions import OVERALL_REGION
from app.compliance.claims import (
    CLAIMS_VERSION,
    DISCLAIMERS,
    LIMITATIONS,
    METRICS,
    MetricKey,
    confidence_band,
)
from app.models import Report, Scan, ScanMetric
from app.narrative import humanize_region
from app.schemas.report import (
    DisclaimersOut,
    ProgressOut,
    ReportOut,
    SuggestionOut,
    TrendPointOut,
    TrendSeriesOut,
)
from app.schemas.scan import (
    AppearanceRangeOut,
    ConfidenceBandOut,
    MetricScoreOut,
    QualityOut,
    RegionScoreOut,
    ScanOut,
)

COMPARABILITY_NOTE = (
    "Trends are only meaningful between photos taken in similar lighting, at a "
    "similar angle and distance. A change in the number can reflect a change in the "
    "photo rather than a change in the skin."
)


def band_to_schema(confidence: float) -> ConfidenceBandOut:
    band = confidence_band(confidence)
    return ConfidenceBandOut(key=band.key, label=band.label, guidance=band.guidance)


def scan_to_schema(scan: Scan) -> ScanOut:
    """Assemble the full scan payload, always with its caveats attached."""
    by_metric: dict[MetricKey, list[ScanMetric]] = defaultdict(list)
    for row in scan.metrics:
        by_metric[row.metric].append(row)

    overlay_metrics = {overlay.metric for overlay in scan.overlays}

    metrics: list[MetricScoreOut] = []
    appearance: AppearanceRangeOut | None = None

    for metric, rows in by_metric.items():
        overall = next((row for row in rows if row.region == OVERALL_REGION), None)
        if overall is None:
            continue

        if metric is MetricKey.skin_age:
            if overall.range_low is not None and overall.range_high is not None:
                appearance = AppearanceRangeOut(
                    low=int(overall.range_low),
                    high=int(overall.range_high),
                    confidence=overall.confidence,
                    note=METRICS[MetricKey.skin_age].how_to_read,
                )
            continue

        copy = METRICS[metric]
        regions = [
            RegionScoreOut(
                region=row.region,
                label=humanize_region(row.region),
                score=row.normalized_score,
                confidence=row.confidence,
                raw_value=row.raw_value,
            )
            for row in rows
            if row.region != OVERALL_REGION
        ]
        regions.sort(key=lambda item: item.score)

        metrics.append(
            MetricScoreOut(
                metric=metric,
                label=copy.label,
                what_it_measures=copy.what_it_measures,
                how_to_read=copy.how_to_read,
                unit=scale_unit(metric),
                score=overall.normalized_score,
                confidence=overall.confidence,
                confidence_band=band_to_schema(overall.confidence),
                regions=regions,
                overlay_available=metric in overlay_metrics,
            )
        )

    # Stable, report-order presentation.
    order = {metric: index for index, metric in enumerate(METRICS)}
    metrics.sort(key=lambda item: order.get(item.metric, 99))

    confidence = scan.overall_confidence or 0.0
    quality_payload = scan.quality or {}

    return ScanOut(
        id=scan.id,
        patient_id=scan.patient_id,
        status=scan.status,
        captured_at=scan.captured_at,
        image_retained=scan.image_retained,
        retention_expires_at=scan.retention_expires_at,
        overall_confidence=confidence,
        confidence_band=band_to_schema(confidence),
        quality=_quality_to_schema(quality_payload),
        metrics=metrics,
        appearance_range=appearance,
        landmark_backend=scan.landmark_backend,
        pipeline_version=scan.pipeline_version,
        claims_version=scan.claims_version or CLAIMS_VERSION,
        disclaimer=DISCLAIMERS.primary,
        limitations=list(LIMITATIONS),
    )


def report_to_schema(scan: Scan, report: Report) -> ReportOut:
    return ReportOut(
        scan=scan_to_schema(scan),
        narrative=report.narrative_text,
        narrative_provider=report.narrative_provider,
        narrative_model=report.narrative_model,
        suggestions=[SuggestionOut(**item) for item in (report.suggestions or [])],
        skipped_low_confidence=[],
        disclaimers=DisclaimersOut(
            primary=DISCLAIMERS.primary,
            badge=DISCLAIMERS.badge,
            report_footer=DISCLAIMERS.report_footer,
        ),
        limitations=list(LIMITATIONS),
        claims_version=report.claims_version,
        generated_at=report.generated_at,
    )


def progress_to_schema(
    patient_id: uuid.UUID, rows: list[tuple[ScanMetric, Scan]]
) -> ProgressOut:
    """Group aggregate metric rows into one trend series per metric."""
    series_points: dict[MetricKey, list[TrendPointOut]] = defaultdict(list)
    for metric_row, scan in rows:
        series_points[metric_row.metric].append(
            TrendPointOut(
                scan_id=scan.id,
                captured_at=scan.captured_at,
                score=metric_row.normalized_score,
                confidence=metric_row.confidence,
            )
        )

    order = {metric: index for index, metric in enumerate(METRICS)}
    series = [
        TrendSeriesOut(
            metric=metric,
            label=METRICS[metric].label,
            points=sorted(points, key=lambda point: point.captured_at),
        )
        for metric, points in series_points.items()
    ]
    series.sort(key=lambda item: order.get(item.metric, 99))

    return ProgressOut(
        patient_id=patient_id,
        series=series,
        comparability_note=COMPARABILITY_NOTE,
        limitations=list(LIMITATIONS),
    )


def _quality_to_schema(payload: dict[str, object]) -> QualityOut:
    from app.compliance.claims import CAPTURE_HINTS

    raw_signals = payload.get("signals") or {}
    signals = {
        str(name): float(value)
        for name, value in dict(raw_signals).items()  # type: ignore[arg-type]
    }
    hints = [str(hint) for hint in (payload.get("hints") or [])]  # type: ignore[union-attr]

    return QualityOut(
        signals=signals,
        hints=hints,
        hint_messages=[CAPTURE_HINTS[hint] for hint in hints if hint in CAPTURE_HINTS],
    )
