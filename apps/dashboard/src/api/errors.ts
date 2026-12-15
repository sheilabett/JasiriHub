// RFC 9457 problem-details parsing. Messages come only from the server's `detail`, which never
// contains tokens or secrets; we never interpolate request data into error text.

export interface ProblemDetails {
  title?: string;
  status?: number;
  detail?: string;
  code?: string;
  errors?: { field: string; message: string }[];
  request_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string | undefined;
  readonly fieldErrors: Record<string, string>;
  readonly requestId: string | undefined;
  readonly retryAfterSeconds: number | undefined;

  constructor(init: {
    status: number;
    message: string;
    code?: string;
    fieldErrors?: Record<string, string>;
    requestId?: string;
    retryAfterSeconds?: number;
  }) {
    super(init.message);
    this.name = "ApiError";
    this.status = init.status;
    this.code = init.code;
    this.fieldErrors = init.fieldErrors ?? {};
    this.requestId = init.requestId;
    this.retryAfterSeconds = init.retryAfterSeconds;
  }

  is(code: string): boolean {
    return this.code === code;
  }
}

const FALLBACK: Record<number, string> = {
  401: "Please sign in again.",
  403: "You do not have permission to do this.",
  404: "That could not be found.",
  429: "Too many attempts. Please try again later.",
  503: "The service is temporarily unavailable. Please try again soon.",
};

export function networkError(): ApiError {
  return new ApiError({
    status: 0,
    code: "network_error",
    message: "We could not reach the server. Check your connection and try again.",
  });
}

function retryAfter(headers: Headers): number | undefined {
  const raw = headers.get("retry-after");
  if (!raw) return undefined;
  const seconds = Number.parseInt(raw, 10);
  return Number.isFinite(seconds) && seconds > 0 ? seconds : undefined;
}

export async function parseProblem(response: Response): Promise<ApiError> {
  let body: ProblemDetails | null = null;
  try {
    body = (await response.json()) as ProblemDetails;
  } catch {
    body = null;
  }
  const fieldErrors: Record<string, string> = {};
  for (const item of body?.errors ?? []) {
    if (item.field && !(item.field in fieldErrors)) fieldErrors[item.field] = item.message;
  }
  const status = response.status;
  const detail = typeof body?.detail === "string" ? body.detail : undefined;
  return new ApiError({
    status,
    code: body?.code,
    message: detail ?? FALLBACK[status] ?? "Something went wrong. Please try again.",
    fieldErrors,
    requestId: body?.request_id ?? response.headers.get("x-request-id") ?? undefined,
    retryAfterSeconds: retryAfter(response.headers),
  });
}

/** Friendly text for an unknown thrown value. Never includes anything but the ApiError message. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429 && error.retryAfterSeconds) {
      const minutes = Math.ceil(error.retryAfterSeconds / 60);
      return `${error.message} Try again in about ${minutes} minute${minutes === 1 ? "" : "s"}.`;
    }
    return error.message;
  }
  return "Something went wrong. Please try again.";
}
