# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**SkinSense AI** — cosmetic skin-appearance analysis for an aesthetic clinic. Staff photograph a patient on a shared clinic device; the app measures six appearance attributes, returns per-region scores with measured confidence, heatmap overlays, and routine suggestions.

The repo is named `SkinDecode`; the product is `SkinSense AI`; Python packages use `skinsense`.

**It is not a medical device and must never behave like one.** See *Invariants* below — several of them are load-bearing for that, and enforced by tests.

## Current state

- `api/` — FastAPI backend: complete (auth, patients, consent, intake, analysis, narrative, suggestions, reports, progress, privacy, retention).
- `web/` — Next.js frontend: login, patient list, consent → capture → report flow, standalone report, progress trends, PWA manifest. No tests yet; manifest icons are placeholders.
- No Alembic revision is committed yet; generate the first one (below).
- **Nothing has been executed.** Both halves were written during a tool outage — no install, no build, no test run. Treat the first successful `pytest` and `next build` as the real acceptance gate.

## Commands

```bash
cp .env.example .env                  # then fill the two REPLACE_ME secrets
docker compose up --build             # postgres:5433, minio:9000/9001, api:8000, web:3000

# first-time schema: no revision is committed, so generate and review one
docker compose exec api alembic revision --autogenerate -m "initial schema"
docker compose exec api alembic upgrade head
docker compose exec api python -m app.scripts.seed_staff   # prints the admin password once

# backend tests
docker compose exec api pytest -q
docker compose exec api pytest tests/test_claims.py -q         # the claims guarantee
docker compose exec api pytest tests/analysis -q               # metrics, quality, calibration
docker compose exec api pytest -m golden -q                    # determinism checks

# backend lint / types — run both before considering a change done
docker compose exec api ruff check .
docker compose exec api mypy app

# frontend
docker compose exec web npm run typecheck
docker compose exec web npm run lint
docker compose exec web npm run build
```


Generate the two required secrets with `openssl rand -hex 32` (JWT_SECRET) and `openssl rand -base64 32` (IMAGE_MASTER_KEY). **Rotating `IMAGE_MASTER_KEY` makes every stored image permanently unreadable** — it wraps every per-image data key.

## Architecture

Request path for the central operation (capture → report):

```
routers/scans.py         reads the upload in capped chunks
  services/scan_service   ← enforces consent, orchestrates everything below
    imaging/intake        validate → EXIF-strip → re-encode  (security boundary)
    analysis/pipeline     detect → normalise scale → quality → measure → score
    narrative/            template (free) or claude (opt-in)
    recommendations/rules scores → routine suggestions
    security/crypto       envelope-encrypt image + overlays
    storage/s3            write ciphertext to MinIO/S3
  services/presenter      assemble the response, attaching mandatory caveats
```

### The analysis pipeline

`analysis/pipeline.py` is the only orchestrator; the modules under it are independent and individually testable.

- **`landmarks.py`** reduces face detection to **twelve named anchors**, not mesh polygons. Two backends produce the same anchors: MediaPipe, and an OpenCV cascade fallback that synthesizes them from canonical proportions. This is why the pipeline still runs where MediaPipe's wheel or model is unavailable. The fallback carries a real confidence penalty (`BACKEND_CONFIDENCE_FACTOR`) and the backend used is recorded on every scan.
- **`regions.py`** builds elliptical regions from those anchors, scaled by interocular distance. Non-skin pixels are removed by **luminance-percentile trimming, never a skin-colour threshold** — colour thresholds are calibrated on light skin and mislabel deeper tones.
- **`pipeline.py` normalises face scale** to `ANALYSIS_INTEROCULAR_PX` (260 px) before measuring. This makes pore/line/texture measurements resolution-independent, bounds filter cost, and keeps tests stable. It **only ever downscales** — upscaling would fabricate detail.
- **`metrics/`** each return `RawMeasurement` in physical units (ITA° spread, a* elevation, micro-contrast, pores/cm², ridge strength). Scale-dependent constants are specified in **millimetres** and converted via `ImageFeatures.pixels_per_mm`.
- **`calibration.py`** maps raw → 0-100 and computes confidence.
- **`metrics/skin_age.py`** is derived from other scores, not measured. It returns a **band, never a point**, and the band widens as confidence falls.

### Invariants — do not break these

1. **All patient-facing copy lives in `compliance/claims.py`** (plus `recommendations/catalog.py` for ingredient text). Never hardcode a disclaimer, metric label, capture hint, or consent string anywhere else. The frontend fetches copy from `GET /meta/claims` for the same reason.
2. **No clinical claim language in generated or displayed text.** `FORBIDDEN_TERMS` includes named dermatological conditions — naming one is the line between describing appearance and asserting a diagnosis. `tests/test_claims.py` walks `finding_strings()` and `catalogue_strings()`. `DISCLAIMERS` is the sole exception, and only because it uses those words to deny them.
3. **Confidence is measured, never assumed.** It comes from `analysis/quality.py` signals and is computed *before* any score exists, so it cannot be back-fitted. Never default it, and never return a score without it.
4. **The skin-tone confidence reduction is real and must stay visible.** Erythema and pigmentation are physically harder to separate at deeper tones; `calibration.tone_confidence_factor` applies the penalty and the report surfaces it. Do not "fix" this by removing the penalty.
5. **Raw physical values are persisted** (`ScanMetric.raw_value`). That is what allows the calibration anchors to be refitted later and historical scans rescored *without re-analysing or retaining images*. Do not drop them.
6. **Consent is enforced in the service layer.** `analysis` scope is required; `photo_storage` decides whether anything visual is kept — and that includes overlays, since an overlay is still a picture of a face.
7. **Every patient-data read or write writes an audit row.** `services/audit.record` scrubs forbidden keys; never put image bytes, tokens, or narrative text in `detail`.
8. **LLM output is validated and rejected, not sanitized.** `narrative/claude.py` fails closed to the template provider.

### Known limitation to be honest about

`calibration.METRIC_SCALES` anchors are **reasoned defaults, not empirically fitted**. Comparisons over time are sound (the pipeline is deterministic); absolute scores are not externally validated against any population. Say so if asked; refit them once the clinic has consented labelled data.

## Conventions

- **Two seams keep deployment open**: `storage/base.ObjectStore` (MinIO now, S3 later — one boto3 implementation covers both via `endpoint_url`) and `narrative/base.NarrativeProvider` (template free by default, Claude when `ANTHROPIC_API_KEY` is set). Both switch by config, not code.
- `analysis/__init__.py` and `services/__init__.py` are **deliberately re-export-free** — their submodules import each other, so re-exporting would create package-level import cycles. Import submodules directly.
- Shared SQLAlchemy `Enum` instances (e.g. `METRIC_KEY_ENUM` in `models/scan.py`) must be defined once and reused across tables, or Postgres gets two `CREATE TYPE` calls for one type.
- `get_session` commits on success and rolls back on exception. Where a failure path must still persist state (the login attempt counter, for instance), **commit explicitly before raising** — otherwise the rollback discards it and the lockout silently never works.
- The session runs with **`autoflush=False`**. Attach children by appending to the relationship (`scan.metrics.append(...)`), not `session.add(...)` — a bare `add` leaves the in-memory collection empty, and the response is built from those collections.
- CPU-bound analysis runs via `analyze_async` (`asyncio.to_thread`). Never call `analyze` directly from a route.
- Tests build `FaceAnchors` by hand rather than invoking a detector, so the suite needs no model download. `tests/conftest.py` has the synthetic-face builders.
- Confirm the current Claude model id against the `claude-api` skill before touching `narrative/claude.py`. `ANTHROPIC_MODEL` is intentionally unset by default and has no hardcoded fallback.

### Frontend conventions

- **The browser never calls FastAPI directly.** Server Components use `lib/api.ts`; browser writes and authenticated images go through the catch-all proxy at `app/api/proxy/[...path]`. That keeps auth cookies first-party and removes CORS entirely.
- **The frontend holds no patient-facing copy.** Disclaimers, metric labels, capture hints, and consent text all come from `GET /meta/claims` or the report payload. Adding a hardcoded string here is the change most likely to let the two halves drift on what the product claims.
- Authenticated images use plain `<img src>` against the proxy, never `next/image` — the optimiser would cache a no-store patient image.
- **Charts**: load the `dataviz` skill before touching `TrendChart`. It is small multiples (one facet per metric, single series each) specifically to avoid needing a six-hue categorical palette. `skin_age` is faceted separately because it is in *years*, not on the 0-100 score scale — merging them would be a two-scale chart.
- Capture has **two paths**: live `getUserMedia` (`CameraCapture`) where the browser allows it, and a file input with `capture="user"` as fallback. `getUserMedia` needs a secure context — `localhost` qualifies, a plain-HTTP LAN IP does not — so the fallback cannot be removed until the clinic server has TLS.
- **The camera preview is mirrored in CSS; the captured frame is not.** Region names are subject-relative, so a flipped capture would file a right-cheek finding on the left cheek. Never add a flip to the canvas `drawImage` to "match" the preview.

