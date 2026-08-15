"""Rate limiting for the two endpoints worth protecting.

Deliberately in-process and dependency-free. On a clinic LAN the API runs as one or
two workers, where an in-memory sliding window is accurate enough and cannot fail
open the way a misconfigured external store can.

If this is ever run across several instances, move the counters to Redis — an
in-process limit multiplies by the number of workers, which this docstring exists to
make obvious rather than surprising.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp


@dataclass(frozen=True, slots=True)
class Rule:
    """Allow `limit` requests per `window_seconds` for paths starting with `prefix`."""

    prefix: str
    method: str
    limit: int
    window_seconds: float


# Login is limited to slow credential guessing; upload to stop one client saturating
# the CPU-bound analysis pipeline for everyone else in the clinic.
DEFAULT_RULES: tuple[Rule, ...] = (
    Rule(prefix="/auth/login", method="POST", limit=10, window_seconds=60.0),
    Rule(prefix="/auth/refresh", method="POST", limit=30, window_seconds=60.0),
    Rule(prefix="/patients", method="POST", limit=60, window_seconds=60.0),
)

# Scan uploads are matched separately because the path contains an id.
SCAN_UPLOAD_RULE = Rule(prefix="/scans", method="POST", limit=20, window_seconds=60.0)


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, rules: tuple[Rule, ...] = DEFAULT_RULES) -> None:
        super().__init__(app)
        self._rules = rules
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        rule = self._match(request)
        if rule is None:
            return await call_next(request)

        key = (rule.prefix, _client_key(request))
        now = time.monotonic()
        window = self._hits[key]

        # Drop timestamps that have aged out of the window.
        cutoff = now - rule.window_seconds
        while window and window[0] < cutoff:
            window.popleft()

        if len(window) >= rule.limit:
            retry_after = max(1, int(rule.window_seconds - (now - window[0])))
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please wait and try again."},
                headers={"Retry-After": str(retry_after)},
            )

        window.append(now)
        return await call_next(request)

    def _match(self, request: Request) -> Rule | None:
        path = request.url.path
        for rule in self._rules:
            if request.method == rule.method and path.startswith(rule.prefix):
                return rule
        # /patients/{id}/scans — an upload, matched by suffix rather than prefix.
        if request.method == "POST" and path.endswith("/scans"):
            return SCAN_UPLOAD_RULE
        return None


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"
