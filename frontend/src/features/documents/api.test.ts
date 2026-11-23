// @vitest-environment node
// Node has one consistent fetch/FormData/File implementation (like a browser), so a multipart
// round-trip is faithful here; jsdom mixes its FormData with Node's Request and loses filenames.

import { describe, expect, it, vi } from "vitest";

import { createApiClient } from "@/lib/api/client";

import { createDocumentsApi, formatBytes, precheckFile } from "./api";

const file = (name: string, size: number) => new File([new Uint8Array(size)], name);

describe("precheckFile", () => {
  it("accepts supported types within the size limit", () => {
    expect(precheckFile(file("Design.PDF", 10))).toBeNull();
    expect(precheckFile(file("notes.markdown", 10))).toBeNull();
  });

  it.each([
    ["a.exe", 10, "unsupported"],
    ["a.txt", 0, "empty"],
    ["a.txt", 20_000_001, "larger than 20 MB"],
  ] as const)("rejects %s (%i bytes)", (name, size, message) => {
    expect(precheckFile(file(name, size))).toContain(message);
  });
});

it("formatBytes", () => {
  expect([formatBytes(500), formatBytes(2_048), formatBytes(3_500_000)]).toEqual(["500 B", "2 KB", "3.5 MB"]);
});

it("upload sends multipart form data with the file", async () => {
  const fetchMock = vi.fn<typeof fetch>(
    async () => new Response(JSON.stringify({ id: "d1" }), { status: 201, headers: { "content-type": "application/json" } }),
  );
  const api = createDocumentsApi(createApiClient({ fetch: fetchMock, baseUrl: "http://test" }));
  await api.upload("p1", new File(["hello"], "notes.txt"));
  const request = fetchMock.mock.calls[0]![0] as Request;
  expect(request.url).toBe("http://test/api/v1/projects/p1/documents");
  expect(request.headers.get("content-type")).toMatch(/^multipart\/form-data; boundary=/);
  const form = await request.formData();
  const sent = form.get("file") as File;
  expect(sent.name).toBe("notes.txt");
  expect(await sent.text()).toBe("hello");
});
