"use client";

import { useState } from "react";

import { overlayUrl } from "@/lib/urls";
import { ConfidenceBadge } from "@/components/report/ConfidenceBadge";
import type { MetricScore } from "@/lib/types";

/**
 * Score colour.
 *
 * A warm-to-cool ramp, not red/amber/green: a traffic light on a cosmetic
 * measurement reads as pass/fail, which is precisely the implication a
 * non-diagnostic tool must avoid.
 */
function scoreColour(score: number): string {
  if (score >= 67) return "var(--color-score-high)";
  if (score >= 34) return "var(--color-score-mid)";
  return "var(--color-score-low)";
}

export function ScoreCard({ metric, scanId }: { metric: MetricScore; scanId: string }) {
  const [showOverlay, setShowOverlay] = useState(false);
  const [showRegions, setShowRegions] = useState(false);

  const rounded = Math.round(metric.score);
  const colour = scoreColour(metric.score);

  return (
    <article className="space-y-3 rounded-card border border-line bg-surface p-4">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-medium text-ink">{metric.label}</h3>
          <p className="mt-0.5 text-xs leading-relaxed text-ink-muted">
            {metric.what_it_measures}
          </p>
        </div>
        <div
          className="shrink-0 text-right text-2xl font-semibold tabular-nums"
          style={{ color: colour }}
        >
          {rounded}
          <span className="text-sm font-normal text-ink-subtle">/100</span>
        </div>
      </header>

      <div
        className="h-1.5 overflow-hidden rounded-full bg-surface-sunken"
        role="img"
        aria-label={`${metric.label}: ${rounded} out of 100`}
      >
        <div
          className="h-full rounded-full"
          style={{ width: `${Math.max(2, rounded)}%`, backgroundColor: colour }}
        />
      </div>

      <p className="text-xs leading-relaxed text-ink-subtle">{metric.how_to_read}</p>

      <ConfidenceBadge band={metric.confidence_band} confidence={metric.confidence} />

      <div className="flex flex-wrap gap-2 pt-1">
        {metric.regions.length > 0 ? (
          <button
            type="button"
            onClick={() => setShowRegions((open) => !open)}
            aria-expanded={showRegions}
            className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink transition-colors hover:border-line-strong"
          >
            {showRegions ? "Hide areas" : `By area (${metric.regions.length})`}
          </button>
        ) : null}

        {metric.overlay_available ? (
          <button
            type="button"
            onClick={() => setShowOverlay((open) => !open)}
            aria-expanded={showOverlay}
            className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink transition-colors hover:border-line-strong"
          >
            {showOverlay ? "Hide highlight" : "Show on photo"}
          </button>
        ) : null}
      </div>

      {showRegions ? (
        <ul className="space-y-1.5 border-t border-line pt-3">
          {metric.regions.map((region) => (
            <li key={region.region} className="flex items-center gap-3 text-xs">
              <span className="w-36 shrink-0 text-ink-muted">{region.label}</span>
              <span className="h-1 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                <span
                  className="block h-full rounded-full"
                  style={{
                    width: `${Math.max(2, Math.round(region.score))}%`,
                    backgroundColor: scoreColour(region.score),
                  }}
                />
              </span>
              <span className="w-8 shrink-0 text-right tabular-nums text-ink">
                {Math.round(region.score)}
              </span>
              {/* Per-region confidence, because a region measured through hair or
                  glare deserves less weight than a cleanly measured one. */}
              <span className="w-10 shrink-0 text-right tabular-nums text-ink-subtle">
                {Math.round(region.confidence * 100)}%
              </span>
            </li>
          ))}
        </ul>
      ) : null}

      {showOverlay ? (
        <figure className="space-y-1.5 border-t border-line pt-3">
          {/* Not next/image: this is an authenticated, no-store response proxied
              per request, so it must not pass through the image optimiser cache. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={overlayUrl(scanId, metric.metric)}
            alt={`Areas where ${metric.label.toLowerCase()} appears most strongly`}
            className="w-full rounded-lg border border-line"
          />
          <figcaption className="text-xs text-ink-subtle">
            Warmer areas are where this measurement is strongest in the photo.
          </figcaption>
        </figure>
      ) : null}
    </article>
  );
}
