"""S3-compatible object store, backed by boto3.

One implementation serves both backends: MinIO is S3-API compatible, so the only
difference is `endpoint_url` and credentials. That keeps a single code path under
test rather than two near-identical clients.

boto3 is synchronous, so every call is offloaded to a worker thread to avoid
blocking the event loop.
"""

from __future__ import annotations

import asyncio
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import StorageBackend, get_settings
from app.storage.base import ObjectNotFoundError, ObjectStoreError

_NOT_FOUND_CODES = {"404", "NoSuchKey", "NotFound"}


class S3ObjectStore:
    """Implements `app.storage.base.ObjectStore` against any S3-compatible endpoint."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None,
        access_key: str,
        secret_key: str,
        region: str,
    ) -> None:
        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(
                signature_version="s3v4",
                retries={"max_attempts": 3, "mode": "standard"},
                # MinIO requires path-style addressing; S3 accepts it too.
                s3={"addressing_style": "path"},
            ),
        )

    async def put(
        self, key: str, data: bytes, *, content_type: str = "application/octet-stream"
    ) -> None:
        def _put() -> None:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )

        await self._run(_put, f"writing {key}")

    async def get(self, key: str) -> bytes:
        def _get() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            body: bytes = response["Body"].read()
            return body

        return await self._run(_get, f"reading {key}", missing_key=key)

    async def delete(self, key: str) -> None:
        def _delete() -> None:
            self._client.delete_object(Bucket=self._bucket, Key=key)

        await self._run(_delete, f"deleting {key}")

    async def delete_prefix(self, prefix: str) -> int:
        """Delete every object under `prefix`, returning how many were removed.

        Used to satisfy patient deletion requests in one call.
        """

        def _delete_prefix() -> int:
            paginator = self._client.get_paginator("list_objects_v2")
            removed = 0
            for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
                contents = page.get("Contents", [])
                if not contents:
                    continue
                batch = [{"Key": item["Key"]} for item in contents]
                self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": batch})
                removed += len(batch)
            return removed

        return await self._run(_delete_prefix, f"deleting prefix {prefix}")

    async def exists(self, key: str) -> bool:
        def _head() -> bool:
            try:
                self._client.head_object(Bucket=self._bucket, Key=key)
                return True
            except ClientError as exc:
                if _is_not_found(exc):
                    return False
                raise

        return await self._run(_head, f"checking {key}")

    async def _run(self, fn: Any, description: str, *, missing_key: str | None = None) -> Any:
        try:
            return await asyncio.to_thread(fn)
        except ClientError as exc:
            if missing_key is not None and _is_not_found(exc):
                raise ObjectNotFoundError(f"no object at {missing_key}") from exc
            raise ObjectStoreError(f"object store failed while {description}") from exc
        except BotoCoreError as exc:
            raise ObjectStoreError(f"object store unreachable while {description}") from exc


def _is_not_found(exc: ClientError) -> bool:
    code = str(exc.response.get("Error", {}).get("Code", ""))
    status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in _NOT_FOUND_CODES or status == 404


@lru_cache
def get_object_store() -> S3ObjectStore:
    settings = get_settings()
    # For real S3, endpoint_url must be None so boto3 resolves the regional endpoint.
    endpoint = (
        settings.storage_endpoint
        if settings.storage_backend is StorageBackend.minio
        else None
    )
    return S3ObjectStore(
        bucket=settings.storage_bucket,
        endpoint_url=endpoint,
        access_key=settings.storage_access_key,
        secret_key=settings.storage_secret_key,
        region=settings.storage_region,
    )
