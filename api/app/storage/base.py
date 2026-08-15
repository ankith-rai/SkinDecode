"""Object-store interface and key layout.

The `ObjectStore` protocol is the seam that keeps this deployment-agnostic: MinIO
locally, hosted S3 later, without touching call sites.

Key layout is patient-prefixed so that satisfying a deletion request is a single
prefix delete rather than a scan of the bucket:

    patients/{patient_id}/scans/{scan_id}/original.enc
    patients/{patient_id}/scans/{scan_id}/overlays/{metric}.enc
    patients/{patient_id}/consents/{consent_id}/signature.enc

Every object under these keys is ciphertext produced by `app.security.crypto`.
"""

from __future__ import annotations

import uuid
from typing import Protocol, runtime_checkable


class ObjectStoreError(Exception):
    """Raised when the object store cannot satisfy a request."""


class ObjectNotFoundError(ObjectStoreError):
    """Raised when a key does not exist."""


@runtime_checkable
class ObjectStore(Protocol):
    """Minimal async object storage surface."""

    async def put(self, key: str, data: bytes, *, content_type: str = ...) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def delete_prefix(self, prefix: str) -> int: ...

    async def exists(self, key: str) -> bool: ...


# ────────────────────────────── key builders ───────────────────────────────


def patient_prefix(patient_id: uuid.UUID) -> str:
    return f"patients/{patient_id}/"


def scan_prefix(patient_id: uuid.UUID, scan_id: uuid.UUID) -> str:
    return f"{patient_prefix(patient_id)}scans/{scan_id}/"


def original_image_key(patient_id: uuid.UUID, scan_id: uuid.UUID) -> str:
    return f"{scan_prefix(patient_id, scan_id)}original.enc"


def overlay_key(patient_id: uuid.UUID, scan_id: uuid.UUID, metric: str) -> str:
    return f"{scan_prefix(patient_id, scan_id)}overlays/{metric}.enc"


def signature_key(patient_id: uuid.UUID, consent_id: uuid.UUID) -> str:
    return f"{patient_prefix(patient_id)}consents/{consent_id}/signature.enc"
