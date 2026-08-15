import Link from "next/link";

import { apiGet } from "@/lib/api";
import { CaptureFlow } from "@/components/CaptureFlow";
import type { Consent, ConsentForm, Patient } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function CapturePage({
  params,
}: {
  params: Promise<{ patientId: string }>;
}) {
  const { patientId } = await params;

  const [patient, consentForm, existingConsent] = await Promise.all([
    apiGet<Patient>(`/patients/${patientId}`),
    apiGet<ConsentForm>("/consent/form"),
    // Returns JSON null when the patient has no active consent.
    apiGet<Consent | null>(`/patients/${patientId}/consent`),
  ]);

  return (
    <div className="space-y-6">
      <nav className="text-sm">
        <Link href={`/patients/${patient.id}`} className="text-accent hover:underline">
          ← {patient.display_name}
        </Link>
      </nav>

      <CaptureFlow
        patient={patient}
        consentForm={consentForm}
        existingConsent={existingConsent}
      />
    </div>
  );
}
