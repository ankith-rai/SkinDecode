import Link from "next/link";

import { apiGet } from "@/lib/api";
import { TrendChart } from "@/components/report/TrendChart";
import { WithdrawConsentButton } from "@/components/WithdrawConsentButton";
import type { Consent, Patient, Progress, ScanListItem } from "@/lib/types";

export const dynamic = "force-dynamic";

const SCOPE_LABELS: Record<string, string> = {
  analysis: "Analysis",
  photo_storage: "Photo storage",
  progress_tracking: "Progress tracking",
};

export default async function PatientPage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const { patientId } = await params;

  const [patient, consent, scans, progress] = await Promise.all([
    apiGet<Patient>(`/patients/${patientId}`),
    apiGet<Consent | null>(`/patients/${patientId}/consent`),
    apiGet<ScanListItem[]>(`/patients/${patientId}/scans`),
    apiGet<Progress>(`/patients/${patientId}/progress`),
  ]);

  const canAnalyse = consent?.is_active === true && consent.scopes.includes("analysis");

  return (
    <div className="space-y-8">
      <nav className="text-sm">
        <Link href="/patients" className="text-accent hover:underline">
          ← Patients
        </Link>
      </nav>

      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            {patient.display_name}
          </h1>
          <p className="mt-1 text-sm text-ink-muted">
            {patient.clinic_reference ? `#${patient.clinic_reference} · ` : ""}
            {scans.length} analysis{scans.length === 1 ? "" : "es"}
            {patient.fitzpatrick_type ? ` · skin type ${patient.fitzpatrick_type}` : ""}
          </p>
        </div>
        <Link
          href={`/patients/${patient.id}/capture`}
          className="touch-target rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-accent-hover"
        >
          {canAnalyse ? "New analysis" : "Take consent & analyse"}
        </Link>
      </header>

      <section className="space-y-2 rounded-card border border-line bg-surface p-4">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-sm font-medium text-ink">Consent</h2>
          {consent?.is_active ? <WithdrawConsentButton patientId={patient.id} /> : null}
        </div>

        {consent?.is_active ? (
          <>
            <p className="text-sm text-ink-muted">
              Granted{" "}
              {new Date(consent.granted_at).toLocaleDateString(undefined, {
                dateStyle: "medium",
              })}{" "}
              · version {consent.version} · photos held {consent.retention_days} days
            </p>
            <ul className="flex flex-wrap gap-2 pt-1">
              {consent.scopes.map((scope) => (
                <li
                  key={scope}
                  className="rounded-full bg-surface-sunken px-2.5 py-0.5 text-xs text-ink-muted"
                >
                  {SCOPE_LABELS[scope] ?? scope}
                </li>
              ))}
            </ul>
            {/* Storage consent is optional, so its absence is a normal state worth
                stating plainly rather than leaving the clinician to infer. */}
            {consent.scopes.includes("photo_storage") ? null : (
              <p className="pt-1 text-xs leading-relaxed text-ink-subtle">
                Photographs are not being kept for this patient. Analyses still produce a
                full report, but there will be no photo or highlight to compare later.
              </p>
            )}
          </>
        ) : (
          <p className="text-sm text-notice-ink">
            No active consent. One is recorded as the first step of an analysis.
          </p>
        )}
      </section>

      <TrendChart progress={progress} />

      <section className="space-y-3">
        <h2 className="text-lg font-semibold tracking-tight text-ink">History</h2>
        {scans.length === 0 ? (
          <p className="rounded-card border border-dashed border-line bg-surface p-6 text-center text-sm text-ink-muted">
            No analyses yet.
          </p>
        ) : (
          <ul className="divide-y divide-line overflow-hidden rounded-card border border-line bg-surface">
            {scans.map((scan) => (
              <li key={scan.id}>
                <Link
                  href={`/scans/${scan.id}`}
                  className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 transition-colors hover:bg-surface-sunken"
                >
                  <span className="text-sm text-ink">
                    {new Date(scan.captured_at).toLocaleString(undefined, {
                      dateStyle: "medium",
                      timeStyle: "short",
                    })}
                  </span>
                  {scan.image_retained ? null : (
                    <span className="text-xs text-ink-subtle">photo not kept</span>
                  )}
                  <span className="ml-auto text-xs tabular-nums text-ink-muted">
                    confidence {Math.round((scan.overall_confidence ?? 0) * 100)}%
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
