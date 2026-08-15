/**
 * Server-side API access.
 *
 * The browser never talks to FastAPI directly. Server Components call `apiGet`
 * here, and browser-initiated writes go through the route handler at
 * `app/api/proxy/[...path]`. Two things fall out of that: auth cookies stay
 * first-party to this origin, and there is no CORS configuration to get wrong.
 *
 * This module is SERVER-ONLY — it imports `next/headers`. Never import it from a
 * component marked `"use client"`, or the build fails. Browser-safe URL builders
 * live in `lib/urls.ts` for exactly that reason.
 */

import { cookies } from "next/headers";
import { cache } from "react";

import type { Claims } from "@/lib/types";

export const API_BASE = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }

  get isUnauthorized(): boolean {
    return this.status === 401;
  }
}

/** Forward the caller's cookies so the API sees the signed-in staff member. */
async function authHeaders(): Promise<HeadersInit> {
  const jar = await cookies();
  const header = jar.toString();
  return header ? { cookie: header } : {};
}

async function readError(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return body.detail;
    // FastAPI validation errors arrive as an array of issue objects.
    if (Array.isArray(body.detail)) return "The submitted values were not accepted.";
  } catch {
    // Fall through to the generic message below.
  }
  return `Request failed (${response.status}).`;
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: await authHeaders(),
    // Patient data must never be served from a cache.
    cache: "no-store",
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readError(response));
  }
  return (await response.json()) as T;
}

/** Like `apiGet`, but a 404 becomes null rather than an exception. */
export async function apiGetOrNull<T>(path: string): Promise<T | null> {
  try {
    return await apiGet<T>(path);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

export async function apiSend<T>(
  path: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = { ...((await authHeaders()) as Record<string, string>) };
  if (body !== undefined) headers["content-type"] = "application/json";

  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readError(response));
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * Claims copy, fetched once per request.
 *
 * Cached per-request rather than across requests so a wording revision on the API
 * takes effect on the next page load without a frontend deploy or restart.
 */
export const getClaims = cache(async (): Promise<Claims> => {
  const response = await fetch(`${API_BASE}/meta/claims`, { cache: "no-store" });
  if (!response.ok) {
    throw new ApiError(response.status, "Could not load application copy.");
  }
  return (await response.json()) as Claims;
});
