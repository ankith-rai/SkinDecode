import Link from "next/link";

import { apiGet } from "@/lib/api";
import { NewPatientForm } from "@/components/NewPatientForm";
import type { PatientListItem } from "@/lib/types";

export const dynamic = "force-dynamic";

function formatDate(value: string | null): string {
  if (!value) return "—";
  return new Date(value).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export default async function PatientsPage() {
  const patients = await apiGet<PatientListItem[]>("/patients");

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Patients</h1>
          <p className="mt-1 text-sm text-ink-muted">
            {patients.length === 0
              ? "No patient profiles yet."
              : `${patients.length} profile${patients.length === 1 ? "" : "s"}.`}
          </p>
        </div>
        <NewPatientForm />
      </div>

      {patients.length === 0 ? (
        <p className="rounded-card border border-dashed border-line bg-surface p-8 text-center text-sm text-ink-muted">
          Create a patient profile to record consent and take the first analysis.
        </p>
      ) : (
        <ul className="divide-y divide-line overflow-hidden rounded-card border border-line bg-surface">
          {patients.map((patient) => (
            <li key={patient.id}>
              <Link
                href={`/patients/${patient.id}`}
                className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3.5 transition-colors hover:bg-surface-sunken"
              >
                <span className="font-medium text-ink">{patient.display_name}</span>
                {patient.clinic_reference ? (
                  <span className="text-xs text-ink-subtle">#{patient.clinic_reference}</span>
                ) : null}

                {/* Consent state is surfaced in the list: staff should know before
                    walking into the room whether a scan is even permitted. */}
                {patient.has_active_consent ? null : (
                  <span className="rounded-full border border-notice-line bg-notice px-2 py-0.5 text-xs text-notice-ink">
                    Consent needed
                  </span>
                )}

                <span className="ml-auto text-xs text-ink-muted">
                  {patient.scan_count} scan{patient.scan_count === 1 ? "" : "s"} · last{" "}
                  {formatDate(patient.last_scan_at)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
