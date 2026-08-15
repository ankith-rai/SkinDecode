import type { ConfidenceBand } from "@/lib/types";

const BAND_STYLES: Record<ConfidenceBand["key"], string> = {
  high: "border-line-strong bg-surface-sunken text-ink-muted",
  moderate: "border-notice-line bg-notice text-notice-ink",
  low: "border-notice-line bg-notice text-notice-ink",
};

/**
 * Confidence, shown next to every score rather than tucked away.
 *
 * The label and guidance both come from the API's claims file — the wording that
 * describes how much to trust a number is not something the frontend should invent.
 */
export function ConfidenceBadge({
  band,
  confidence,
  showGuidance = false,
}: {
  band: ConfidenceBand;
  confidence: number;
  showGuidance?: boolean;
}) {
  const percent = Math.round(confidence * 100);

  return (
    <div className="space-y-1">
      <span
        className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium ${BAND_STYLES[band.key]}`}
        title={band.guidance}
      >
        {band.label}
        <span className="tabular-nums opacity-70">{percent}%</span>
      </span>
      {showGuidance ? (
        <p className="text-xs leading-relaxed text-ink-subtle">{band.guidance}</p>
      ) : null}
    </div>
  );
}
