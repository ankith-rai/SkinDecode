# SkinSense AI

Cosmetic skin-appearance analysis for aesthetic clinics. Staff photograph a patient on a shared clinic device; the app measures six appearance attributes and returns per-region scores with measured confidence, heatmap overlays showing where each finding sits, and routine suggestions.

> **This is not a medical device.** It measures how skin looks in a photograph. It does not provide a diagnosis and cannot identify or rule out any medical condition. Nothing it produces is a substitute for professional medical advice. It has not been reviewed by any regulator and must not be used to make medical decisions.

The repository is named `SkinDecode` for historical reasons; the product is **SkinSense AI** and Python packages use `skinsense`.

---

## Status

**Pre-alpha. Under active bring-up — not ready for patient use.**

| Area | State |
|---|---|
| Backend (`api/`) | Complete: auth, patients, consent, intake, analysis, narrative, suggestions, reports, progress, privacy, retention |
| Frontend (`web/`) | Complete: login, patient list, consent → capture → report, progress trends, PWA manifest |
| Test suite | 209 backend tests passing; no frontend tests yet |
| Database migrations | Generated and applied successfully |
| Face detection | MediaPipe working, OpenCV cascade fallback working |
| End-to-end capture → report | **Being brought up.** Update this row once a full analysis completes in the browser |
| Clinical validation | None. See [Known limitations](#known-limitations) |

---

## What it measures

Six attributes, across seven facial regions (forehead, both cheeks, nose, both periocular areas, chin):

| Attribute | Method |
|---|---|
| Tone evenness | Robust spread of ITA° (Individual Typology Angle) in CIELAB |
| Visible redness | Regional `a*` elevation above the face-wide median |
| Surface smoothness | Band-passed micro-contrast, normalised for brightness |
| Pore visibility | Density of small dark blobs per cm², via difference-of-Gaussians |
| Fine lines | Frangi ridge filter response, top-tail mean |
| Skin appearance range | Weighted composite of the three above — reported as a **range in years, never a single figure** |

Everything is computed by deterministic computer vision, not a neural network. The same photograph always produces the same numbers, which is what makes change between visits meaningful. A language model, if configured, writes the patient-facing prose *from those numbers only* — it never sees the image and cannot introduce a finding.

**Confidence is measured, not asserted.** Seven image-quality signals — sharpness, exposure, clipping, lighting uniformity, head pose, resolution, and region coverage — are combined into a per-metric confidence before any score exists. A dark, soft, or off-angle photo visibly lowers it and the report says so.

---

## Running it locally

Everything runs on your machine at zero cost. No cloud account, no API keys required.

**Requirements:** Docker with Compose.

```bash
git clone <this repo> && cd SkinDecode
cp .env.example .env
```

Fill in the two secrets in `.env`:

```bash
openssl rand -hex 32       # -> JWT_SECRET
openssl rand -base64 32    # -> IMAGE_MASTER_KEY
```

> `IMAGE_MASTER_KEY` wraps every stored image's encryption key. **Rotating it makes all previously stored photographs permanently unreadable.** Back it up before you change it.

Then:

```bash
docker compose up --build

# First run only: generate and apply the schema, then review the migration.
docker compose exec api alembic revision --autogenerate -m "initial schema"
docker compose exec api alembic upgrade head

# Create the first admin account. The password is printed once.
docker compose exec api python -m app.scripts.seed_staff
```

| Service | URL |
|---|---|
| Web app | http://localhost:3000 |
| API docs | http://localhost:8000/docs |
| MinIO console | http://localhost:9001 |
| Postgres | `localhost:5433` |

Sign in at `localhost:3000` with the seeded credentials, create a patient, complete the consent step, and capture a photo.

Set `SEED_STAFF_EMAIL` to choose your own address. Avoid the special-use domains `.local`, `.localhost`, `.test`, `.invalid`, `.arpa` and `.onion` — email validation rejects them, and an account created at such an address can never sign in.

---

## Verifying and diagnosing

```bash
docker compose exec api pytest -q                  # full suite
docker compose exec api pytest tests/test_claims.py -q   # the claims guarantee
docker compose exec api ruff check . && docker compose exec api mypy app
docker compose exec web npm run typecheck
```

`GET /health` reports whether face detection is genuinely usable — it constructs the detector rather than merely checking that the import succeeded.

When a photograph is rejected, point the probe at it. It runs the real pipeline and prints every stage — intake, detection, region coverage, all quality signals, skin tone — so a rejection can be attributed rather than guessed at:

```bash
cp ~/Desktop/photo.jpg api/probe.jpg
docker compose exec api python -m app.scripts.probe_face probe.jpg
```

---

## Privacy and consent

Facial photographs are biometric data — special-category under GDPR, and covered by India's DPDP Act and BIPA-style US state laws. That shaped the architecture rather than being added afterwards:

- **Consent is versioned, scoped, and withdrawable**, and enforced in the service layer so no client bug or direct API call can bypass it. `analysis` is required; `photo_storage` is optional.
- **Declining photo storage still yields a full report.** The image is analysed in memory and discarded, and the heatmap overlays are not kept either — an overlay is still a picture of someone's face.
- **Envelope encryption.** Every stored image gets its own AES-256-GCM key, wrapped by the master key. Object storage only ever holds ciphertext, bound to its storage path so an object cannot be read under another patient's record.
- **Uploads are sanitised, not trusted.** Magic-byte sniffing rather than file extensions, decompression-bomb limits, EXIF stripped including GPS, and re-encoding to a JPEG we produced — which defuses polyglot files.
- **Retention windows** are set by consent and enforced by a purge that deletes both the object and its wrapped key.
- **Every access to patient data is audited.** Audit rows survive patient deletion, so an erasure stays provable.
- **Subject access and erasure** are admin-only endpoints under `/privacy`.

---

## Known limitations

Stated plainly because they change how a result should be read.

**Absolute scores are not validated.** The anchors mapping raw measurements onto 0–100 are reasoned defaults, not fitted to data — there is no labelled corpus to fit them against yet. Comparisons over time are sound because the pipeline is deterministic; a score of 72 corresponds to no published population percentile. Raw physical values are persisted so the scale can be refitted later and historical scans rescored without re-analysing or retaining images.

**Colour metrics are less reliable on deeper skin tones.** Melanin absorbs across the visible spectrum, compressing the `a*` range that carries the redness signal, so separating erythema from baseline pigmentation is physically harder. This is a property of reflectance photography, not a formula that can be improved. Confidence is reduced accordingly and shown next to the score rather than hidden. Texture, pores and fine lines are unaffected — they are measured from surface relief, not colour.

**One photograph, one moment.** Lighting, camera, angle and makeup all move the numbers. Trends only mean something between photographs taken in similar conditions.

**The appearance range is a formula, not a prediction.** No trained regressor sits behind it. It is reported as a band that widens as confidence falls.

**Facial hair reduces chin and lower-face coverage.** Beard growth is correctly excluded as a coarse dark feature, which means those regions come back low-confidence or unmeasurable on bearded patients.

**MediaPipe is pinned below 0.11**, which removed the legacy `solutions` API. Porting to `mp.tasks.vision.FaceLandmarker` is the durable fix and needs a build-time model download.

**Regulatory review has not happened.** The claims wording is deliberately conservative and mechanically enforced by a test, but it is not a substitute for legal or regulatory advice before any real patient use.

---

## Repository layout

```
api/                     FastAPI backend, Python 3.12
  app/analysis/          face anchors, regions, six metrics, quality, calibration
  app/compliance/        claims.py — every patient-facing string, in one place
  app/security/          envelope encryption, tokens, password hashing
  app/services/          orchestration the routers delegate to
web/                     Next.js frontend, App Router + TypeScript
docker-compose.yml        postgres + minio + api + web
CLAUDE.md                 architecture and invariants, for contributors
```

Two seams keep deployment open: `storage/base.ObjectStore` (MinIO now, S3 later — one implementation serves both) and `narrative/base.NarrativeProvider` (free deterministic templates by default, Claude when a key is set). Both switch by configuration, not code.

---

## Contributing

Read **[CLAUDE.md](CLAUDE.md)** first. It documents the invariants that are load-bearing for the non-diagnostic boundary — in particular that all patient-facing copy lives in `compliance/claims.py`, that confidence is never defaulted, and that the skin-tone confidence reduction must stay visible.

## Licence

None yet. Add one before publishing or sharing this repository.

---

*Last updated: August 2026*
