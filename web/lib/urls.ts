/**
 * Browser-safe URL builders.
 *
 * Deliberately separate from `lib/api.ts`. That module imports `next/headers`, which
 * makes it server-only — so a client component importing *anything* from it, even a
 * pure string function, drags `next/headers` into the client bundle and fails the
 * build. These helpers are needed by client components (`ScoreCard`) and server
 * components alike, so they live somewhere with no server imports at all.
 *
 * Both point at the proxy rather than the API directly, so the request carries the
 * session cookie and no token is needed in the markup.
 */

/** The analysed photograph for a scan. */
export function imageUrl(scanId: string): string {
  return `/api/proxy/scans/${scanId}/image`;
}

/** The heatmap overlay for one metric of a scan. */
export function overlayUrl(scanId: string, metric: string): string {
  return `/api/proxy/scans/${scanId}/overlays/${metric}`;
}
