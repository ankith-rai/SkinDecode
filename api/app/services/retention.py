"""Retention enforcement.

Consent sets a retention window per patient; this purges stored images once it
elapses. Scores and reports are kept — they are not photographs, and the clinic
needs the history — but the image objects and their wrapped keys go.

Clearing `wrapped_key` matters as much as deleting the object: without the wrapped
data key the ciphertext is unrecoverable even if a copy survived in a backup.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models import AuditAction, Scan
from app.services import audit
from app.storage.base import ObjectStore, ObjectStoreError
from app.storage.s3 import get_object_store


@dataclass(frozen=True, slots=True)
class PurgeResult:
    scans_purged: int
    objects_deleted: int
    failures: int

    @property
    def is_clean(self) -> bool:
        return self.failures == 0


async def purge_expired(
    session: AsyncSession,
    *,
    store: ObjectStore | None = None,
    now: datetime | None = None,
) -> PurgeResult:
    """Delete stored images whose retention window has passed."""
    settings = get_settings()
    if not settings.retention_purge_enabled:
        return PurgeResult(0, 0, 0)

    object_store = store or get_object_store()
    cutoff = now or datetime.now(UTC)

    result = await session.execute(
        select(Scan)
        .options(selectinload(Scan.overlays))
        .where(
            Scan.image_retained.is_(True),
            Scan.retention_expires_at.is_not(None),
            Scan.retention_expires_at <= cutoff,
        )
    )
    scans = list(result.scalars().all())

    deleted = 0
    failures = 0

    for scan in scans:
        keys = [scan.storage_key, *[overlay.storage_key for overlay in scan.overlays]]
        for key in [key for key in keys if key]:
            try:
                await object_store.delete(key)
                deleted += 1
            except ObjectStoreError:
                # Keep going: one unreachable object must not stall the whole purge.
                failures += 1

        _forget_image(scan)
        for overlay in scan.overlays:
            _forget_image(overlay)

        await audit.record(
            session,
            action=AuditAction.retention_purge,
            entity_type="scan",
            entity_id=scan.id,
            patient_id=scan.patient_id,
            detail={"objects_deleted": len(keys)},
        )

    return PurgeResult(scans_purged=len(scans), objects_deleted=deleted, failures=failures)


def _forget_image(record: Scan | object) -> None:
    """Clear every field needed to read the image back."""
    for field in ("storage_key", "wrapped_key", "nonce", "sha256", "size_bytes"):
        if hasattr(record, field):
            setattr(record, field, None)
    if isinstance(record, Scan):
        record.image_retained = False
        record.retention_expires_at = None
