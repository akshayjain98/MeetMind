import { describe, expect, it, vi } from "vitest";

import { createApiClient, unwrap } from "./client";
import { ApiError } from "./errors";

const json = (status: number, body: unknown, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });

function clientReturning(response: Response | Error | DOMException) {
  const fetchMock = vi.fn<typeof fetch>(async () => {
    // Check for Response, not Error: jsdom's DOMException doesn't extend Error.
    if (!(response instanceof Response)) throw response;
    return response;
  });
  return { client: createApiClient({ fetch: fetchMock, baseUrl: "http://test" }), fetchMock };
}

describe("unwrap", () => {
  it("returns data on success and sends same-origin credentials", async () => {
    const { client, fetchMock } = clientReturning(json(200, { registered: true }));
    await expect(unwrap(client.GET("/api/v1/auth/status"))).resolves.toEqual({ registered: true });
    const request = fetchMock.mock.calls[0]![0] as Request;
    expect(request.url).toBe("http://test/api/v1/auth/status");
    expect(request.credentials).toBe("same-origin");
  });

  it("throws ApiError built from the error envelope", async () => {
    const { client } = clientReturning(
      json(401, {
        error: { code: "unauthenticated", message: "Authentication required.", details: null, request_id: "r1" },
      }),
    );
    const err = await unwrap(client.GET("/api/v1/auth/me")).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 401, code: "unauthenticated", requestId: "r1" });
  });

  it("maps fetch failures to a network_error", async () => {
    const { client } = clientReturning(new TypeError("Failed to fetch"));
    await expect(unwrap(client.GET("/api/v1/health"))).rejects.toMatchObject({
      status: 0,
      code: "network_error",
    });
  });

  it("re-throws aborts untouched", async () => {
    const { client } = clientReturning(new DOMException("aborted", "AbortError"));
    await expect(unwrap(client.GET("/api/v1/health"))).rejects.toMatchObject({ name: "AbortError" });
  });
});
