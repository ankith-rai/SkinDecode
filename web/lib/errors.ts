/**
 * Reading error messages out of an API response.
 *
 * Every client component needs this, and the reason it exists as a shared helper is a
 * bug it already caused: `detail` was assumed to be a string, a validation failure
 * returned an array of Pydantic error objects, and React crashed trying to render an
 * object as a child. Anything that reaches component state has to be a string, and
 * that guarantee belongs in one place rather than in four `catch` blocks.
 *
 * The API now normalises `detail` to a string, but this stays defensive: a proxy
 * error page, an HTML 502, or a future endpoint could all return another shape.
 */

interface MessageLike {
  msg?: unknown;
}

function extractMessage(value: unknown): string | null {
  if (typeof value === "string") return value;
  if (value && typeof value === "object" && "msg" in value) {
    const { msg } = value as MessageLike;
    if (typeof msg === "string") return msg;
  }
  return null;
}

/** Always resolves to a displayable string — never an object, never undefined. */
export async function readErrorDetail(response: Response, fallback: string): Promise<string> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    // Not JSON at all (an HTML error page, or an empty body).
    return fallback;
  }

  if (!body || typeof body !== "object") return fallback;

  const { detail } = body as { detail?: unknown };

  const direct = extractMessage(detail);
  if (direct) return direct;

  if (Array.isArray(detail)) {
    const parts = detail.map(extractMessage).filter((part): part is string => part !== null);
    if (parts.length > 0) return parts.join("; ");
  }

  return fallback;
}
