import type { components } from "./schema";

type ErrorEnvelope = components["schemas"]["ErrorResponse"];

/** Normalized failure from the MeetMind API (or from failing to reach it). */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly requestId: string | null;

  constructor(args: {
    status: number;
    code: string;
    message: string;
    details?: unknown;
    requestId?: string | null;
  }) {
    super(args.message);
    this.name = "ApiError";
    this.status = args.status;
    this.code = args.code;
    this.details = args.details ?? null;
    this.requestId = args.requestId ?? null;
  }

  /**
   * Field-level messages from a 422, keyed by dotted body path, e.g.
   * `{ username: "...", "experience.0.title": "..." }`. Errors on the body as a whole are keyed "".
   */
  get fieldErrors(): Record<string, string> {
    if (this.code !== "validation_error" || !Array.isArray(this.details)) return {};
    const out: Record<string, string> = {};
    for (const item of this.details as unknown[]) {
      if (!isRecord(item) || !Array.isArray(item.loc) || typeof item.msg !== "string") continue;
      const [where, ...path] = item.loc as unknown[];
      if (where !== "body") continue;
      const key = path.map(String).join(".");
      if (!(key in out)) out[key] = cleanMessage(item.msg);
    }
    return out;
  }
}

/** Pydantic prefixes custom validator messages with "Value error, ". */
function cleanMessage(msg: string): string {
  return msg.replace(/^Value error, /, "");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isErrorEnvelope(body: unknown): body is ErrorEnvelope {
  return (
    isRecord(body) &&
    isRecord(body.error) &&
    typeof body.error.code === "string" &&
    typeof body.error.message === "string"
  );
}

export function toApiError(status: number, body: unknown, requestId: string | null): ApiError {
  if (isErrorEnvelope(body)) {
    return new ApiError({
      status,
      code: body.error.code,
      message: body.error.message,
      details: body.error.details,
      requestId: body.error.request_id ?? requestId,
    });
  }
  return new ApiError({
    status,
    code: "unexpected_response",
    message: `Unexpected server response (HTTP ${status}).`,
    requestId,
  });
}

export const NETWORK_ERROR_MESSAGE = "Cannot reach the MeetMind server. Is the backend running?";
