"use client";

import { useRouter } from "next/navigation";
import { useCallback, useRef, useState } from "react";

import { CameraCapture, useCameraSupport } from "@/components/CameraCapture";
import { ReportView } from "@/components/report/ReportView";
import { readErrorDetail } from "@/lib/errors";
import type { Consent, ConsentForm, Patient, Report, Scan } from "@/lib/types";

type Step = "consent" | "capture" | "analyzing" | "report";

/**
 * The capture flow: consent, then photograph, then report.
 *
 * Consent comes first and is not skippable — the API refuses a scan without it, and
 * the UI is ordered to match rather than relying on that refusal.
 *
 * Two capture paths, because neither covers every device:
 *  - **Live camera** (`CameraCapture`) where `getUserMedia` is available. That needs a
 *    secure context, which `localhost` satisfies but a plain-HTTP LAN IP does not.
 *  - **File input** with `capture="user"`, which opens the native camera on iPad and
 *    Android, and a file picker on a desktop.
 */
export function CaptureFlow({
  patient,
  consentForm,
  existingConsent,
}: {
  patient: Patient;
  consentForm: ConsentForm;
  existingConsent: Consent | null;
}) {
  const router = useRouter();

  const hasAnalysisConsent =
    existingConsent?.is_active === true && existingConsent.scopes.includes("analysis");

  const [step, setStep] = useState<Step>(hasAnalysisConsent ? "capture" : "consent");
  const [scopes, setScopes] = useState<string[]>(
    consentForm.sections.filter((section) => section.required).map((section) => section.scope),
  );
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setBusy] = useState(false);
  const [isCameraOpen, setCameraOpen] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraSupported = useCameraSupport();

  const requiredScopes = consentForm.sections
    .filter((section) => section.required)
    .map((section) => section.scope);
  const allRequiredGranted = requiredScopes.every((scope) => scopes.includes(scope));

  function toggleScope(scope: string) {
    setScopes((current) =>
      current.includes(scope) ? current.filter((item) => item !== scope) : [...current, scope],
    );
  }

  async function submitConsent() {
    setError(null);
    setBusy(true);

    const response = await fetch(`/api/proxy/patients/${patient.id}/consent`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        scopes,
        evidence: {
          // Non-identifying context only: enough to show where consent was taken.
          captured_in: "clinic_device",
          locale: typeof navigator !== "undefined" ? navigator.language : null,
        },
      }),
    });

    setBusy(false);

    if (!response.ok) {
      setError(await readErrorDetail(response, "Consent could not be recorded."));
      return;
    }
    setStep("capture");
  }

  const onFileChosen = useCallback((chosen: File | null) => {
    setError(null);
    setFile(chosen);
    setPreviewUrl((previous) => {
      if (previous) URL.revokeObjectURL(previous);
      return chosen ? URL.createObjectURL(chosen) : null;
    });
  }, []);

  async function analyse() {
    if (!file) return;

    setError(null);
    setStep("analyzing");

    const body = new FormData();
    body.append("photo", file);

    const scanResponse = await fetch(`/api/proxy/patients/${patient.id}/scans`, {
      method: "POST",
      body,
    });

    if (!scanResponse.ok) {
      setError(await readErrorDetail(scanResponse, "The photo could not be analysed."));
      setStep("capture");
      return;
    }

    const scan = (await scanResponse.json()) as Scan;

    const reportResponse = await fetch(`/api/proxy/scans/${scan.id}/report`);
    if (!reportResponse.ok) {
      setError("The analysis finished but its report could not be loaded.");
      setStep("capture");
      return;
    }

    setReport((await reportResponse.json()) as Report);
    setStep("report");
    router.refresh();
  }

  function startOver() {
    onFileChosen(null);
    setReport(null);
    setStep("capture");
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  // ── consent ──────────────────────────────────────────────────────────────

  if (step === "consent") {
    return (
      <section className="space-y-5">
        <div>
          <h2 className="text-lg font-semibold tracking-tight text-ink">Consent</h2>
          <p className="mt-1 text-sm text-ink-muted">
            Read through this with {patient.display_name} before taking a photograph.
          </p>
        </div>

        <p className="rounded-card border border-notice-line bg-notice p-4 text-sm leading-relaxed text-notice-ink">
          {consentForm.disclaimer}
        </p>

        <ul className="space-y-3">
          {consentForm.sections.map((section) => (
            <li key={section.scope} className="rounded-card border border-line bg-surface p-4">
              <label className="flex cursor-pointer gap-3">
                <input
                  type="checkbox"
                  checked={scopes.includes(section.scope)}
                  onChange={() => toggleScope(section.scope)}
                  className="mt-0.5 size-5 shrink-0 accent-[var(--color-accent)]"
                />
                <span className="space-y-1">
                  <span className="flex flex-wrap items-baseline gap-2">
                    <span className="font-medium text-ink">{section.title}</span>
                    <span className="text-xs text-ink-subtle">
                      {section.required ? "Required" : "Optional"}
                    </span>
                  </span>
                  <span className="block text-sm leading-relaxed text-ink-muted">
                    {section.body}
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ul>

        <p className="text-xs leading-relaxed text-ink-subtle">
          {consentForm.withdrawal_notice} Photographs kept under this consent are held for{" "}
          {consentForm.default_retention_days} days.
        </p>

        {error ? (
          <p role="alert" className="text-sm text-score-low">
            {error}
          </p>
        ) : null}

        <button
          type="button"
          onClick={submitConsent}
          disabled={!allRequiredGranted || isBusy}
          className="touch-target w-full rounded-lg bg-accent px-4 py-2.5 text-base font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-50 sm:w-auto"
        >
          {isBusy ? "Recording…" : "Record consent"}
        </button>
        {!allRequiredGranted ? (
          <p className="text-xs text-ink-subtle">
            The required permission must be granted before an analysis can be taken.
          </p>
        ) : null}
      </section>
    );
  }

  // ── analysing ────────────────────────────────────────────────────────────

  if (step === "analyzing") {
    return (
      <section className="space-y-3 py-12 text-center" aria-live="polite" aria-busy="true">
        <p className="text-base font-medium text-ink">Measuring…</p>
        <p className="text-sm text-ink-muted">
          Detecting the face, placing measurement areas, and taking readings. This usually
          takes a few seconds.
        </p>
      </section>
    );
  }

  // ── report ───────────────────────────────────────────────────────────────

  if (step === "report" && report) {
    return (
      <div className="space-y-6">
        <ReportView report={report} />
        <div className="flex flex-wrap gap-2 border-t border-line pt-4">
          <button
            type="button"
            onClick={startOver}
            className="touch-target rounded-lg border border-line px-4 py-2 text-sm text-ink"
          >
            Take another photo
          </button>
          <button
            type="button"
            onClick={() => router.push(`/patients/${patient.id}`)}
            className="touch-target rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-accent-hover"
          >
            Done
          </button>
        </div>
      </div>
    );
  }

  // ── capture ──────────────────────────────────────────────────────────────

  return (
    <section className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold tracking-tight text-ink">Photograph</h2>
        <p className="mt-1 text-sm text-ink-muted">{consentForm.capture_notice}</p>
      </div>

      <div className="space-y-2 rounded-card border border-line bg-surface p-4">
        <p className="text-sm font-medium text-ink">For a readable result</p>
        {/* Prevention beats the retake: these are the four signals the quality
            assessment actually measures, stated before the photo is taken. */}
        <ul className="list-inside list-disc space-y-1 text-sm leading-relaxed text-ink-muted">
          <li>Even, indirect light — facing a window or lamp, not lit from one side</li>
          <li>Face square to the camera, not turned or tilted</li>
          <li>Hair clear of the face; glasses off</li>
          <li>Close enough that the face fills most of the frame</li>
        </ul>
      </div>

      <div className="space-y-3">
        {isCameraOpen ? (
          <CameraCapture
            onCapture={(captured) => {
              onFileChosen(captured);
              setCameraOpen(false);
            }}
            onCancel={() => setCameraOpen(false)}
          />
        ) : (
          <div className="flex flex-wrap gap-2">
            {/*
              Live capture is offered first where the browser allows it — on a laptop
              the file input below opens a file picker, not a camera. On a tablet
              `capture="user"` does open the native camera, so both paths are useful.
            */}
            {cameraSupported ? (
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setCameraOpen(true);
                }}
                className="touch-target rounded-lg border border-accent bg-accent-soft px-4 py-2 text-sm font-medium text-accent transition-colors hover:border-accent-hover"
              >
                Use camera
              </button>
            ) : null}
            <label
              htmlFor="photo"
              className="touch-target cursor-pointer rounded-lg border border-line px-4 py-2 text-sm text-ink transition-colors hover:border-line-strong"
            >
              {file ? "Choose a different file" : "Choose a photo"}
            </label>
          </div>
        )}

        <input
          ref={fileInputRef}
          id="photo"
          type="file"
          accept="image/jpeg,image/png,image/webp"
          capture="user"
          onChange={(event) => onFileChosen(event.target.files?.[0] ?? null)}
          className="sr-only"
        />

        {previewUrl && !isCameraOpen ? (
          <figure className="space-y-1.5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={previewUrl}
              alt="Photograph selected for analysis"
              className="max-h-96 w-full rounded-card border border-line object-contain"
            />
            <figcaption className="text-xs text-ink-subtle">
              Check the framing and lighting before measuring.
            </figcaption>
          </figure>
        ) : null}
      </div>

      {error ? (
        <p role="alert" className="rounded-card border border-notice-line bg-notice p-3 text-sm text-notice-ink">
          {error}
        </p>
      ) : null}

      <button
        type="button"
        onClick={analyse}
        disabled={!file || isCameraOpen}
        className="touch-target w-full rounded-lg bg-accent px-4 py-2.5 text-base font-medium text-white transition-colors hover:bg-accent-hover disabled:opacity-50 sm:w-auto"
      >
        Measure this photo
      </button>
    </section>
  );
}
