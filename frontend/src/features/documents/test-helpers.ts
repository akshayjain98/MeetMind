import { vi } from "vitest";

import type { DocumentRead, DocumentsApi } from "./api";

export function doc(overrides: Partial<DocumentRead> = {}): DocumentRead {
  return {
    id: "d1",
    original_filename: "design.md",
    content_type: "text/markdown",
    size_bytes: 2048,
    status: "ready",
    error_message: null,
    chunk_count: 3,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

export function fakeDocumentsApi(overrides: Partial<DocumentsApi> = {}): DocumentsApi {
  return {
    list: vi.fn(async () => []),
    upload: vi.fn(async (_p: string, file: File) => doc({ id: "new", original_filename: file.name, status: "uploaded" })),
    remove: vi.fn(async () => undefined),
    reprocess: vi.fn(async () => doc({ status: "uploaded" })),
    search: vi.fn(async () => []),
    ...overrides,
  };
}
