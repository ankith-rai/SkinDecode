import Link from "next/link";

import { apiGet } from "@/lib/api";
import { imageUrl } from "@/lib/urls";
import { ReportView } from "@/components/report/ReportView";
import type { Report } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function ScanReportPage({
  params,
}: {
  params: Promise<{ scanId: string }>;
}) {
  const { scanId } = await params;
  const report = await apiGet<Report>(`/scans/${scanId}/report`);

  return (
    <div className="space-y-6">
      <nav className="text-sm">
        <Link href={`/patients/${report.scan.patient_id}`} className="text-accent hover:underline">
          ← Patient
        </Link>
      </nav>

      {report.scan.image_retained ? (
        <figure className="space-y-1.5">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={imageUrl(report.scan.id)}
            alt="Photograph analysed for this report"
            className="max-h-80 rounded-card border border-line object-contain"
          />
          <figcaption className="text-xs text-ink-subtle">
            {report.scan.retention_expires_at
              ? `Held until ${new Date(report.scan.retention_expires_at).toLocaleDateString(undefined, { dateStyle: "medium" })}.`
              : "Retention period not set."}
          </figcaption>
        </figure>
      ) : (
        <p className="rounded-card border border-line bg-surface p-4 text-sm text-ink-muted">
          The photograph for this analysis was not kept, so there is no image or highlight
          to show. The measurements below were taken before it was discarded.
        </p>
      )}

      <ReportView report={report} />
    </div>
  );
}
