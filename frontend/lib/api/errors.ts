/**
 * Typed error for every non-2xx API response. The backend always returns
 * `{"error": {"code", "message", "details", "request_id"}}`.
 */
export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
    request_id?: string | null;
  };
}

export interface FieldIssue {
  field: string;
  message: string;
  type?: string | null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(status: number, body: ApiErrorBody | undefined, fallbackMessage?: string) {
    const message =
      body?.error?.message ?? fallbackMessage ?? "Something went wrong. Please try again.";
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = body?.error?.code ?? (status === 0 ? "network_error" : "error");
    this.details = body?.error?.details ?? null;
    this.requestId = body?.error?.request_id ?? null;
  }

  get isUnauthorized(): boolean {
    return this.status === 401;
  }

  /** Field-level validation issues keyed by field name (`body.email` → `email`). */
  get fieldErrors(): Record<string, string> {
    if (this.code !== "validation_error" || !Array.isArray(this.details)) return {};
    const result: Record<string, string> = {};
    for (const issue of this.details as FieldIssue[]) {
      const key = issue.field.split(".").filter((part) => part !== "body" && part !== "query").join(".");
      if (key && !(key in result)) result[key] = issue.message;
    }
    return result;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/**
 * When the web server itself couldn't reach the API (server-rendered pages): the visitor's own
 * connection is fine, so don't tell them to check it.
 */
export const SERVER_UNREACHABLE_MESSAGE = "We couldn't reach UniBridge's servers just now. Please try again in a moment.";

/** A server-rendered request that failed for reasons the visitor can't fix (no response, or 5xx). */
export function isServerSideOutage(status: number): boolean {
  return status === 0 || status >= 500;
}

/** Human-friendly message for any thrown value. */
export function errorMessage(error: unknown, fallback = "Something went wrong. Please try again."): string {
  if (isApiError(error)) {
    if (error.status === 0) return "We couldn't reach UniBridge. Check your connection and try again.";
    if (error.status >= 500) return "Something went wrong on our side. Please try again in a moment.";
    return error.message;
  }
  return fallback;
}
