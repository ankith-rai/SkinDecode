"use client";

import { useState } from "react";

import type { Progress, TrendPoint, TrendSeries } from "@/lib/types";

/**
 * Score trends, as small multiples.
 *
 * Why facets rather than one six-line chart: six series on shared axes needs six
 * distinguishable hues, which is where categorical palettes start failing for
 * colour-vision deficiency. One facet per metric means one series per chart, so
 * identity is carried by the facet title and no palette separation is required.
 *
 * The appearance range is faceted separately because it is measured in years, not on
 * the 0-100 score scale. Putting both on one axis would be a two-scale chart, which
 * is misleading regardless of how it is labelled.
 *
 * Confidence is encoded as a hollow marker below the "usable" threshold, and stated
 * outright in the tooltip and table — a point measured through poor light should not
 * look identical to a reliable one.
 */

const VIEW_WIDTH = 320;
const VIEW_HEIGHT = 120;
const PAD = { top: 14, right: 16, bottom: 22, left: 30 };

const PLOT_WIDTH = VIEW_WIDTH - PAD.left - PAD.right;
const PLOT_HEIGHT = VIEW_HEIGHT - PAD.top - PAD.bottom;

// Below this, the marker is drawn hollow. Matches the API's "moderate" band floor.
const LOW_CONFIDENCE = 0.45;

const SCORE_DOMAIN: [number, number] = [0, 100];
const AGE_DOMAIN: [number, number] = [20, 70];

type Hovered = { series: string; index: number } | null;

function timestamp(point: TrendPoint): number {
  return new Date(point.captured_at).getTime();
}

function shortDate(value: string): string {
  return new Date(value).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function Facet({
  series,
  domain,
  unit,
  timeRange,
  hovered,
  onHover,
}: {
  series: TrendSeries;
  domain: [number, number];
  unit: string;
  timeRange: [number, number];
  hovered: Hovered;
  onHover: (next: Hovered) => void;
}) {
  const [minValue, maxValue] = domain;
  const [minTime, maxTime] = timeRange;
  const timeSpan = maxTime - minTime || 1;

  const x = (point: TrendPoint) =>
    PAD.left + ((timestamp(point) - minTime) / timeSpan) * PLOT_WIDTH;
  const y = (value: number) =>
    PAD.top + (1 - (value - minValue) / (maxValue - minValue)) * PLOT_HEIGHT;

  const points = series.points;
  const first = points[0];
  const last = points[points.length - 1];
  const path = points.map((point) => `${x(point)},${y(point.score)}`).join(" ");

  const active = hovered?.series === series.metric ? points[hovered.index] : undefined;

  return (
    <figure className="space-y-1 rounded-card border border-line bg-surface p-3">
      <figcaption className="flex items-baseline justify-between gap-2">
        <span className="text-sm font-medium text-ink">{series.label}</span>
        {last ? (
          <span className="text-xs tabular-nums text-ink-muted">
            {Math.round(last.score)}
            <span className="text-ink-subtle"> {unit}</span>
          </span>
        ) : null}
      </figcaption>

      {points.length === 0 ? (
        <p className="py-6 text-center text-xs text-ink-subtle">No measurements yet.</p>
      ) : (
        <svg
          viewBox={`0 0 ${VIEW_WIDTH} ${VIEW_HEIGHT}`}
          className="w-full"
          role="img"
          aria-label={`${series.label} over ${points.length} visit${points.length === 1 ? "" : "s"}`}
        >
          {/* Recessive gridlines at the ends and midpoint of the scale. */}
          {[minValue, (minValue + maxValue) / 2, maxValue].map((value) => (
            <g key={value}>
              <line
                x1={PAD.left}
                x2={PAD.left + PLOT_WIDTH}
                y1={y(value)}
                y2={y(value)}
                stroke="var(--color-line)"
                strokeWidth={1}
              />
              <text
                x={PAD.left - 6}
                y={y(value) + 3}
                textAnchor="end"
                fontSize={8}
                fill="var(--color-ink-subtle)"
              >
                {Math.round(value)}
              </text>
            </g>
          ))}

          {points.length > 1 ? (
            <polyline
              points={path}
              fill="none"
              stroke="var(--color-accent)"
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          ) : null}

          {points.map((point, index) => {
            const isLowConfidence = point.confidence < LOW_CONFIDENCE;
            return (
              <circle
                key={point.scan_id}
                cx={x(point)}
                cy={y(point.score)}
                r={4.5}
                fill={isLowConfidence ? "var(--color-surface)" : "var(--color-accent)"}
                stroke="var(--color-accent)"
                strokeWidth={2}
                tabIndex={0}
                role="button"
                aria-label={`${shortDate(point.captured_at)}: ${Math.round(point.score)}, confidence ${Math.round(point.confidence * 100)}%`}
                onMouseEnter={() => onHover({ series: series.metric, index })}
                onMouseLeave={() => onHover(null)}
                onFocus={() => onHover({ series: series.metric, index })}
                onBlur={() => onHover(null)}
                style={{ cursor: "pointer" }}
              />
            );
          })}

          {/* Direct labels on the first and last visit only — never every point. */}
          {first ? (
            <text
              x={PAD.left}
              y={VIEW_HEIGHT - 6}
              fontSize={8}
              fill="var(--color-ink-subtle)"
            >
              {shortDate(first.captured_at)}
            </text>
          ) : null}
          {last && points.length > 1 ? (
            <text
              x={PAD.left + PLOT_WIDTH}
              y={VIEW_HEIGHT - 6}
              textAnchor="end"
              fontSize={8}
              fill="var(--color-ink-subtle)"
            >
              {shortDate(last.captured_at)}
            </text>
          ) : null}

          {active ? (
            <g pointerEvents="none">
              <rect
                x={Math.min(x(active) - 46, VIEW_WIDTH - 94)}
                y={Math.max(y(active.score) - 34, 2)}
                width={92}
                height={28}
                rx={4}
                fill="var(--color-ink)"
                opacity={0.92}
              />
              <text
                x={Math.min(x(active) - 40, VIEW_WIDTH - 88)}
                y={Math.max(y(active.score) - 22, 14)}
                fontSize={8.5}
                fill="var(--color-surface)"
              >
                {shortDate(active.captured_at)} · {Math.round(active.score)} {unit}
              </text>
              <text
                x={Math.min(x(active) - 40, VIEW_WIDTH - 88)}
                y={Math.max(y(active.score) - 11, 25)}
                fontSize={8.5}
                fill="var(--color-surface)"
                opacity={0.8}
              >
                confidence {Math.round(active.confidence * 100)}%
              </text>
            </g>
          ) : null}
        </svg>
      )}
    </figure>
  );
}

export function TrendChart({ progress }: { progress: Progress }) {
  const [hovered, setHovered] = useState<Hovered>(null);

  const withPoints = progress.series.filter((series) => series.points.length > 0);
  if (withPoints.length === 0) return null;

  const allTimes = withPoints.flatMap((series) => series.points.map(timestamp));
  const timeRange: [number, number] = [Math.min(...allTimes), Math.max(...allTimes)];

  const scoreSeries = withPoints.filter((series) => series.metric !== "skin_age");
  const ageSeries = withPoints.find((series) => series.metric === "skin_age");

  const visitCount = Math.max(...withPoints.map((series) => series.points.length));

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold tracking-tight text-ink">Over time</h2>
        <p className="text-xs text-ink-subtle">
          Hollow markers are measurements taken from a lower-quality photo.
        </p>
      </div>

      {visitCount < 2 ? (
        <p className="rounded-card border border-dashed border-line bg-surface p-4 text-sm text-ink-muted">
          Only one analysis so far. Trends appear from the second visit — take the next
          photo in similar light, at a similar angle and distance, for a comparison that
          means something.
        </p>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2">
        {scoreSeries.map((series) => (
          <Facet
            key={series.metric}
            series={series}
            domain={SCORE_DOMAIN}
            unit="/100"
            timeRange={timeRange}
            hovered={hovered}
            onHover={setHovered}
          />
        ))}
        {/* Separate facet and axis: years, not a 0-100 score. */}
        {ageSeries ? (
          <Facet
            series={ageSeries}
            domain={AGE_DOMAIN}
            unit="yrs"
            timeRange={timeRange}
            hovered={hovered}
            onHover={setHovered}
          />
        ) : null}
      </div>

      <p className="text-xs leading-relaxed text-notice-ink">{progress.comparability_note}</p>

      {/* Table view: the chart must never be the only way to read the data. */}
      <details className="rounded-card border border-line bg-surface">
        <summary className="cursor-pointer px-4 py-2.5 text-sm font-medium text-ink">
          View as table
        </summary>
        <div className="overflow-x-auto border-t border-line">
          <table className="w-full text-left text-sm">
            <thead className="text-xs text-ink-subtle">
              <tr>
                <th scope="col" className="px-4 py-2 font-medium">
                  Measurement
                </th>
                <th scope="col" className="px-4 py-2 font-medium">
                  Date
                </th>
                <th scope="col" className="px-4 py-2 text-right font-medium">
                  Value
                </th>
                <th scope="col" className="px-4 py-2 text-right font-medium">
                  Confidence
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {withPoints.flatMap((series) =>
                series.points.map((point) => (
                  <tr key={`${series.metric}-${point.scan_id}`}>
                    <td className="px-4 py-2 text-ink">{series.label}</td>
                    <td className="px-4 py-2 text-ink-muted">
                      {shortDate(point.captured_at)}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums text-ink">
                      {Math.round(point.score)}
                      {series.metric === "skin_age" ? " yrs" : ""}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums text-ink-muted">
                      {Math.round(point.confidence * 100)}%
                    </td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
