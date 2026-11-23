import createClient, { type Client } from "openapi-fetch";

import { ApiError, NETWORK_ERROR_MESSAGE, toApiError } from "./errors";
import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type ApiClient = Client<paths>;

/**
 * Typed client for the MeetMind API. Browser-only: requests go to this origin's `/api/*`,
 * which Next.js rewrites to the backend, so the httpOnly session cookie rides along
 * automatically. `fetch` is injectable for tests.
 */
export function createApiClient(options: { fetch?: typeof fetch; baseUrl?: string } = {}): ApiClient {
  return createClient<paths>({
    baseUrl: options.baseUrl ?? "",
    credentials: "same-origin",
    fetch: options.fetch,
  });
}

type FetchResult<T> = { data?: T; error?: unknown; response: Response };

/** Resolve an openapi-fetch call to its data, or throw a normalized {@link ApiError}. */
export async function unwrap<T>(call: Promise<FetchResult<T>>): Promise<T> {
  let result: FetchResult<T>;
  try {
    result = await call;
  } catch (cause) {
    // Name check, not instanceof: DOMException classes differ across realms (e.g. jsdom vs Node).
    if (isAbortError(cause)) throw cause;
    throw new ApiError({ status: 0, code: "network_error", message: NETWORK_ERROR_MESSAGE });
  }
  const { data, error, response } = result;
  if (!response.ok) {
    throw toApiError(response.status, error, response.headers.get("x-request-id"));
  }
  return data as T;
}

function isAbortError(value: unknown): boolean {
  return typeof value === "object" && value !== null && (value as { name?: unknown }).name === "AbortError";
}

let browserClient: ApiClient | null = null;

/** Shared browser client (stateless apart from config, so a singleton is safe). */
export function getApiClient(): ApiClient {
  browserClient ??= createApiClient();
  return browserClient;
}
