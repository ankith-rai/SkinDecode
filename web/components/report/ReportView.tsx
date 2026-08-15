import { ConfidenceBadge } from "@/components/report/ConfidenceBadge";
import { ScoreCard } from "@/components/report/ScoreCard";
import type { Report } from "@/lib/types";

const SLOT_LABELS: Record<string, string> = {
  morning: "Morning",
  evening: "Evening",
  either: "Either",
};

export function ReportView({ report }: { report: Report }) {
  const { scan } = report;
  const capturedAt = new Date(scan.captured_at).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });

  return (
    <div className="space-y-8">
      <header className="space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold tracking-tight text-ink">
              Appearance report
            </h2>
            <p className="mt-0.5 text-sm text-ink-muted">{capturedAt}</p>
          </div>
          <ConfidenceBadge
            band={scan.confidence_band}
            confidence={scan.overall_confidence}
            showGuidance
          />
        </div>

        {/*
          Capture problems come first. If the photo was poor, the clinician should
          know that before reading a single number, not after.
        */}
        {scan.quality.hint_messages.length > 0 ? (
          <div className="space-y-1.5 rounded-card border border-notice-line bg-notice p-4">
            <p className="text-sm font-medium text-notice-ink">
              This photo limits what can be measured
            </p>
            <ul className="list-inside list-disc space-y-1 text-sm leading-relaxed text-notice-ink">
              {scan.quality.hint_messages.map((message) => (
                <li key={message}>{message}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </header>

      <section className="space-y-2">
        <h3 className="text-sm font-medium text-ink">Summary</h3>
        <p className="text-sm leading-relaxed text-ink">{report.narrative}</p>
      </section>

      {scan.appearance_range ? (
        <section className="space-y-2 rounded-card border border-line bg-surface p-4">
          <h3 className="text-sm font-medium text-ink">Skin appearance range</h3>
          {/* Rendered as a range, never a single figure — there is no trained model
              behind it, so a point estimate would imply precision that is not there. */}
          <p className="text-3xl font-semibold tabular-nums text-ink">
            {scan.appearance_range.low}–{scan.appearance_range.high}
          </p>
          <p className="text-xs leading-relaxed text-ink-subtle">
            {scan.appearance_range.note}
          </p>
        </section>
      ) : null}

      <section className="space-y-3">
        <h3 className="text-sm font-medium text-ink">Measurements</h3>
        <div className="grid gap-4 sm:grid-cols-2">
          {scan.metrics.map((metric) => (
            <ScoreCard key={metric.metric} metric={metric} scanId={scan.id} />
          ))}
        </div>
      </section>

      {report.suggestions.length > 0 ? (
        <section className="space-y-3">
          <h3 className="text-sm font-medium text-ink">Routine suggestions</h3>
          <ul className="space-y-3">
            {report.suggestions.map((suggestion) => (
              <li
                key={suggestion.key}
                className="space-y-1.5 rounded-card border border-line bg-surface p-4"
              >
                <div className="flex flex-wrap items-baseline gap-2">
                  <h4 className="font-medium text-ink">{suggestion.title}</h4>
                  <span className="rounded-full bg-surface-sunken px-2 py-0.5 text-xs text-ink-muted">
                    {SLOT_LABELS[suggestion.slot] ?? suggestion.slot}
                  </span>
                </div>
                <p className="text-sm leading-relaxed text-ink-muted">{suggestion.detail}</p>
                {suggestion.caution ? (
                  <p className="text-xs leading-relaxed text-notice-ink">
                    {suggestion.caution}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>

          {/*
            Attributes that were measured too unreliably to advise on are named, not
            silently omitted — otherwise their absence looks like "nothing to report".
          */}
          {report.skipped_low_confidence.length > 0 ? (
            <p className="text-xs leading-relaxed text-ink-subtle">
              No suggestions were derived for {report.skipped_low_confidence.join(", ")} —
              these were not measured reliably enough in this photo to base advice on.
            </p>
          ) : null}
        </section>
      ) : null}

      <details className="rounded-card border border-line bg-surface">
        <summary className="cursor-pointer px-4 py-3 text-sm font-medium text-ink">
          What this measurement cannot tell you
        </summary>
        <ul className="list-inside list-disc space-y-2 border-t border-line px-4 py-3 text-sm leading-relaxed text-ink-muted">
          {report.limitations.map((limitation) => (
            <li key={limitation}>{limitation}</li>
          ))}
        </ul>
      </details>

      <footer className="space-y-2 border-t border-line pt-4">
        <p className="text-xs leading-relaxed text-notice-ink">{report.disclaimers.primary}</p>
        {/* Provenance, so a stored report stays interpretable years later. */}
        <p className="text-xs text-ink-subtle">
          Summary written by: {report.narrative_provider}
          {report.narrative_model ? ` (${report.narrative_model})` : ""} · pipeline{" "}
          {scan.pipeline_version ?? "—"} · copy {report.claims_version} · face geometry{" "}
          {scan.landmark_backend ?? "—"}
        </p>
      </footer>
    </div>
  );
}
