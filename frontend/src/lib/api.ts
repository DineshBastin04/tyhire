const BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

/**
 * A failed HTTP response. `message` is the human-readable reason (the backend's
 * `{"detail": ...}` when present, otherwise the raw body or a status fallback) so it can be
 * shown straight to the user — e.g. in an error toast. `status` is kept for callers that
 * need to branch on the code (e.g. ignoring a 409) without string-matching the message.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly statusText: string;
  readonly body: string;

  constructor(status: number, statusText: string, detail: string, body: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.statusText = statusText;
    this.body = body;
  }
}

/**
 * FastAPI reports a 422 as an array of per-error objects, each carrying `loc` (the field
 * path), `msg`, and `input` — the entire rejected payload. Stringifying that whole structure
 * put a wall of JSON in front of the user, with the one sentence that mattered buried in the
 * middle of it. This keeps the messages and drops everything else, `input` included: it is
 * noise here, and on this app it is a form full of someone's data.
 */
function formatValidationErrors(detail: unknown[]): string | null {
  const lines = detail
    .map((item) => {
      if (!item || typeof item !== "object") return null;
      const { msg, loc } = item as { msg?: unknown; loc?: unknown };
      if (typeof msg !== "string" || !msg.trim()) return null;
      // Pydantic v2 prefixes anything raised from a custom validator with "Value error, ".
      const text = msg.replace(/^value error,\s*/i, "").trim();
      // loc is ["body"] for a whole-model rule and ["body", "field"] for a single field, so
      // dropping "body" leaves either nothing or the field name worth naming.
      const path = Array.isArray(loc)
        ? loc.filter((part): part is string => typeof part === "string" && part !== "body")
        : [];
      return path.length > 0 ? `${path.join(" → ")}: ${text}` : text;
    })
    .filter((line): line is string => line !== null);

  return lines.length > 0 ? lines.join("\n") : null;
}

export interface ParsedValidationErrors {
  /** Keyed by the API field name, e.g. `title`, `salary_band_max`. */
  fields: Record<string, string>;
  /** Messages belonging to the whole payload rather than one field — a model-level rule
   * such as "minimum salary must not exceed the maximum" has `loc: ["body"]` and no field
   * to sit under, so it needs somewhere else to go. */
  general: string[];
}

/**
 * Splits a 422 into per-field messages so a form can show each one under the field it is
 * about, instead of printing the lot at the bottom.
 *
 * `ApiError.message` already carries a readable summary (formatValidationErrors above) and
 * stays the right thing for a toast. This is for the other case: a form that owns the
 * fields and can point at them. Anything that is not a 422 returns nothing, so a caller
 * can ask unconditionally and fall back to the message.
 */
export function parseFieldErrors(error: unknown): ParsedValidationErrors {
  const empty: ParsedValidationErrors = { fields: {}, general: [] };
  if (!(error instanceof ApiError) || error.status !== 422) return empty;

  let detail: unknown;
  try {
    detail = (JSON.parse(error.body) as { detail?: unknown }).detail;
  } catch {
    return empty;
  }
  if (!Array.isArray(detail)) return empty;

  const fields: Record<string, string> = {};
  const general: string[] = [];
  for (const item of detail) {
    if (!item || typeof item !== "object") continue;
    const { msg, loc } = item as { msg?: unknown; loc?: unknown };
    if (typeof msg !== "string" || !msg.trim()) continue;
    // Pydantic v2 prefixes anything raised from a custom validator with "Value error, ".
    const text = msg.replace(/^value error,\s*/i, "").trim();
    const path = Array.isArray(loc)
      ? loc.filter((part): part is string => typeof part === "string" && part !== "body")
      : [];
    const field = path[0];
    // First message per field wins: a field with two complaints is still one field, and a
    // box can only usefully say one thing at a time.
    if (field) {
      if (!fields[field]) fields[field] = text;
    } else {
      general.push(text);
    }
  }
  return { fields, general };
}

function extractDetail(status: number, statusText: string, body: string): string {
  try {
    const parsed = JSON.parse(body);
    if (parsed && typeof parsed === "object" && "detail" in parsed) {
      const detail = (parsed as { detail: unknown }).detail;
      if (typeof detail === "string" && detail.trim()) return detail;
      if (Array.isArray(detail)) {
        const formatted = formatValidationErrors(detail);
        if (formatted) return formatted;
      }
      // Some other shape entirely — better a compact dump than swallowing the reason.
      if (detail != null) return JSON.stringify(detail);
    }
  } catch {
    // Body wasn't JSON (HTML error page, plain text, empty) — fall through to the raw text.
  }
  return body.trim() || `${status} ${statusText}`.trim() || "Request failed";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, { credentials: "include", ...init });
  if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
    // HR session missing/expired — the backend is the real authorization boundary; this
    // just avoids leaving an HR page stuck silently failing its data fetches.
    window.location.href = "/login";
  }
  if (!res.ok) {
    const body = await res.text();
    throw new ApiError(res.status, res.statusText, extractDetail(res.status, res.statusText, body), body);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export function getJson<T>(path: string, extraHeaders?: Record<string, string>): Promise<T> {
  return request<T>(path, extraHeaders ? { headers: extraHeaders } : undefined);
}

export function postJson<T>(path: string, body: unknown, extraHeaders?: Record<string, string>): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...extraHeaders },
    body: JSON.stringify(body),
  });
}

export function postForm<T>(path: string, form: FormData, extraHeaders?: Record<string, string>): Promise<T> {
  return request<T>(path, { method: "POST", body: form, headers: extraHeaders });
}

export function putJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function patchJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function deleteJson<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/**
 * Finalize + score an interview from the interviewer's side — the fallback for when the
 * candidate's laptop dies mid-interview and their browser never POSTs /complete. Idempotent on the
 * server (a no-op if the candidate already completed it), so it's safe to fire on every End Call.
 */
export function interviewerCompleteInterview<T>(sessionId: string, interviewerToken: string): Promise<T> {
  return postJson<T>(
    `/interviews/${sessionId}/interviewer-complete`,
    {},
    { "X-Interviewer-Token": interviewerToken },
  );
}

export const MEDIA_BASE_URL = BASE_URL.replace(/\/api\/v1\/?$/, "");

export { BASE_URL };
