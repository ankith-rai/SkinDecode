"""Application configuration.

Settings are read from the environment (see `.env.example`). Anything that would
be unsafe to leave at its development default is validated here rather than
failing later at the point of use.
"""

from __future__ import annotations

import base64
from enum import StrEnum
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_PREFIX = "REPLACE_ME"


class Environment(StrEnum):
    development = "development"
    production = "production"


class NarrativeProvider(StrEnum):
    """Which implementation writes the patient-facing report prose.

    `auto` keeps the app free by default: it only reaches for Claude when an API
    key is actually present, and otherwise uses the deterministic template
    provider. Both produce the same report structure.
    """

    auto = "auto"
    template = "template"
    claude = "claude"


class StorageBackend(StrEnum):
    minio = "minio"
    s3 = "s3"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── core ──
    app_name: str = "SkinSense AI"
    environment: Environment = Environment.development
    log_level: str = "INFO"
    # Comma-separated browser origins allowed to call the API.
    cors_origins: str = "http://localhost:3000"

    # ── database ──
    database_url: str = (
        "postgresql+asyncpg://skinsense:change-me-locally@localhost:5433/skinsense"
    )

    # ── auth ──
    jwt_secret: str = f"{PLACEHOLDER_PREFIX}_openssl_rand_hex_32"
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_ttl_days: int = Field(default=14, ge=1, le=90)

    # ── image encryption ──
    # Base64-encoded 32-byte master key that wraps each scan's per-image data key.
    image_master_key: str = f"{PLACEHOLDER_PREFIX}_openssl_rand_base64_32"

    # ── object storage ──
    storage_backend: StorageBackend = StorageBackend.minio
    storage_endpoint: str = "http://localhost:9000"
    storage_access_key: str = "minioadmin"
    storage_secret_key: str = "minioadmin"
    storage_bucket: str = "skinsense-images"
    storage_region: str = "us-east-1"

    # ── retention ──
    default_retention_days: int = Field(default=365, ge=1, le=3650)
    retention_purge_enabled: bool = True

    # ── narrative ──
    narrative_provider: NarrativeProvider = NarrativeProvider.auto
    anthropic_api_key: str = ""
    anthropic_model: str = ""

    # ── uploads ──
    max_upload_bytes: int = Field(default=12 * 1024 * 1024, ge=64 * 1024)
    max_image_dimension: int = Field(default=4096, ge=512)
    min_image_dimension: int = Field(default=480, ge=64)

    @field_validator("log_level")
    @classmethod
    def _upper_log_level(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def _reject_placeholders_in_production(self) -> Settings:
        if self.environment is not Environment.production:
            return self
        unset = [
            name
            for name in ("jwt_secret", "image_master_key")
            if str(getattr(self, name)).startswith(PLACEHOLDER_PREFIX)
        ]
        if unset:
            raise ValueError(
                f"{', '.join(unset)} still hold placeholder values. "
                "Generate real secrets before running in production."
            )
        return self

    @model_validator(mode="after")
    def _validate_min_max_dimensions(self) -> Settings:
        if self.min_image_dimension >= self.max_image_dimension:
            raise ValueError("min_image_dimension must be smaller than max_image_dimension")
        return self

    @property
    def master_key_bytes(self) -> bytes:
        """Decode the base64 master key, failing loudly if it is unusable."""
        if self.image_master_key.startswith(PLACEHOLDER_PREFIX):
            # Development convenience: derive a stable throwaway key so the app
            # runs out of the box. Production is blocked by the validator above.
            return b"dev-only-insecure-master-key-32b"
        try:
            raw = base64.b64decode(self.image_master_key, validate=True)
        except (ValueError, TypeError) as exc:  # pragma: no cover - config error path
            raise ValueError(
                "IMAGE_MASTER_KEY must be valid base64. Generate with: openssl rand -base64 32"
            ) from exc
        if len(raw) != 32:
            raise ValueError(
                f"IMAGE_MASTER_KEY must decode to 32 bytes, got {len(raw)}. "
                "Generate with: openssl rand -base64 32"
            )
        return raw

    @property
    def resolved_narrative_provider(self) -> NarrativeProvider:
        """Concrete provider to use, after resolving `auto`."""
        if self.narrative_provider is NarrativeProvider.auto:
            return (
                NarrativeProvider.claude
                if self.anthropic_api_key.strip()
                else NarrativeProvider.template
            )
        return self.narrative_provider

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.production

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
