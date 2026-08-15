"""FastAPI application entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import __version__
from app.analysis.landmarks import backend_status
from app.analysis.pipeline import PIPELINE_VERSION
from app.compliance.claims import (
    CAPTURE_HINTS,
    CLAIMS_VERSION,
    CONFIDENCE_BANDS,
    CONSENT_VERSION,
    DISCLAIMERS,
    LIMITATIONS,
    METRICS,
    ClinicalClaimError,
)
from app.config import get_settings
from app.db import dispose_engine, get_engine
from app.rate_limit import RateLimitMiddleware
from app.routers import auth, consent, patients, privacy, reports, scans

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)

    # Log actual detection capability at startup, not just importability. A server
    # that cannot detect faces at all should be obvious from the first log lines
    # rather than discovered by a clinician retaking photographs.
    backends = backend_status()
    if backends["mediapipe_usable"]:
        logger.info("Face detection: MediaPipe FaceMesh ready.")
    elif backends["cascade_usable"]:
        logger.warning(
            "Face detection: MediaPipe unusable (%s) — falling back to the OpenCV "
            "cascade. Region placement will be approximate and confidence reduced.",
            backends["mediapipe_error"] or "unknown reason",
        )
    else:
        logger.error(
            "Face detection is UNAVAILABLE: MediaPipe (%s) and the OpenCV cascade are "
            "both unusable. Every analysis will fail until this is fixed.",
            backends["mediapipe_error"] or "unknown reason",
        )

    yield
    await dispose_engine()


settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description=(
        "Cosmetic skin-appearance analysis. Measures how skin looks in a photograph. "
        "Not a medical device and not a diagnostic tool."
    ),
    lifespan=lifespan,
    # The schema describes patient-data endpoints; not served publicly in production.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None,
    openapi_url=None if settings.is_production else "/openapi.json",
)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,  # required: auth travels in httpOnly cookies
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next: Any) -> Any:
    """Attach hardening headers, and forbid caching of every response.

    `no-store` is applied globally rather than per-route: almost every response here
    contains patient data, so the safe default is the restrictive one.
    """
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"
    )
    response.headers.setdefault("Cache-Control", "no-store, private")
    if get_settings().is_production:
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return validation failures as a readable string, not raw Pydantic objects.

    FastAPI's default 422 body puts a list of error dicts in `detail`, which differs
    in shape from every other error this API returns. Any client that reasonably
    assumes `detail` is a string then breaks on it. Normalising here means one
    contract: `detail` is always a human-readable string.

    Field values are deliberately not echoed — a rejected value may be a password or
    a patient identifier.
    """
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": _describe_validation_errors(exc)},
    )


def _describe_validation_errors(exc: RequestValidationError) -> str:
    messages: list[str] = []
    for error in exc.errors():
        location = [
            str(part)
            for part in error.get("loc", ())
            if part not in {"body", "query", "path", "header", "cookie"}
        ]
        field = ".".join(location)
        message = str(error.get("msg", "is not valid"))
        messages.append(f"{field}: {message}" if field else message)
    return "; ".join(messages) or "The submitted values were not accepted."


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Return unhandled failures as JSON, and log the traceback.

    Starlette's default 500 body is plain text, so a client that reasonably parses
    `detail` out of JSON gets nothing and can only show a generic message — which
    hides the failure from the person reporting it. The response stays deliberately
    non-specific because an exception message can carry a file path, a query, or a
    patient identifier; the detail goes to the server log instead.
    """
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": (
                "Something went wrong on the server and the request was not "
                "completed. The error has been logged."
            )
        },
    )


@app.exception_handler(ClinicalClaimError)
async def clinical_claim_handler(request: Request, exc: ClinicalClaimError) -> JSONResponse:
    """Fail closed if generated text ever fails the claims check.

    Reaching here means text that could imply a diagnosis was about to be shown. The
    detail is logged for investigation and withheld from the response.
    """
    logger.error("Blocked a response containing clinical claim language: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": (
                "The report could not be produced safely and was withheld. "
                "Please try again."
            )
        },
    )


app.include_router(auth.router)
app.include_router(patients.router)
app.include_router(consent.router)
app.include_router(scans.router)
app.include_router(reports.router)
app.include_router(privacy.router)


@app.get("/health", tags=["meta"])
async def health() -> JSONResponse:
    """Liveness plus a database round-trip, used by the container healthcheck."""
    database_ok = True
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - report any failure as unhealthy
        logger.warning("Health check database probe failed: %s", exc)
        database_ok = False

    backends = backend_status()
    payload = {
        "status": "ok" if database_ok else "degraded",
        "version": __version__,
        "database": "ok" if database_ok else "unreachable",
        # The backend that would actually run, verified by constructing it — not just
        # whether the import succeeded, which says nothing about detection working.
        "landmark_backend": backends["effective_backend"],
        "landmark_detail": backends,
        "narrative_provider": settings.resolved_narrative_provider.value,
    }
    return JSONResponse(
        status_code=status.HTTP_200_OK if database_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload,
    )


@app.get("/meta/claims", tags=["meta"])
async def claims() -> dict[str, Any]:
    """Every patient-facing string the frontend needs, from the single source.

    Served rather than duplicated in the frontend so a wording revision ships without
    a frontend release, and so there is exactly one place to review claims.
    """
    return {
        "claims_version": CLAIMS_VERSION,
        "consent_version": CONSENT_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "disclaimers": {
            "primary": DISCLAIMERS.primary,
            "badge": DISCLAIMERS.badge,
            "report_footer": DISCLAIMERS.report_footer,
            "capture_notice": DISCLAIMERS.capture_notice,
            "low_confidence": DISCLAIMERS.low_confidence,
        },
        "limitations": list(LIMITATIONS),
        "metrics": [
            {
                "key": str(key),
                "label": copy.label,
                "what_it_measures": copy.what_it_measures,
                "how_to_read": copy.how_to_read,
            }
            for key, copy in METRICS.items()
        ],
        "confidence_bands": [
            {"key": band.key, "label": band.label, "guidance": band.guidance}
            for band in CONFIDENCE_BANDS
        ],
        "capture_hints": dict(CAPTURE_HINTS),
    }
