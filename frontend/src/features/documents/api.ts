import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type DocumentRead = Schemas["DocumentRead"];
export type SearchHit = Schemas["SearchHit"];

/** Mirrors backend limits (backend/app/rag/extraction.py, MEETMIND_MAX_UPLOAD_BYTES). */
export const ACCEPTED_EXTENSIONS = [".pdf", ".docx", ".md", ".markdown", ".txt"] as const;
export const MAX_UPLOAD_BYTES = 20_000_000;

export interface DocumentsApi {
  list(projectId: string): Promise<DocumentRead[]>;
  upload(projectId: string, file: File): Promise<DocumentRead>;
  remove(projectId: string, documentId: string): Promise<void>;
  reprocess(projectId: string, documentId: string): Promise<DocumentRead>;
  search(projectId: string, query: string, k?: number): Promise<SearchHit[]>;
}

export function createDocumentsApi(client: ApiClient = getApiClient()): DocumentsApi {
  const project = (id: string) => ({ path: { project_id: id } });
  const doc = (projectId: string, documentId: string) => ({
    path: { project_id: projectId, document_id: documentId },
  });
  return {
    list: (projectId) =>
      unwrap(client.GET("/api/v1/projects/{project_id}/documents", { params: project(projectId) })),
    upload: (projectId, file) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/documents", {
          params: project(projectId),
          // The schema types binary fields as string; send real multipart form data.
          body: { file: file as unknown as string },
          bodySerializer: (body) => {
            const form = new FormData();
            // Pass the filename explicitly: the backend detects type from it, and some FormData
            // implementations drop the name of File objects from other realms.
            form.append("file", body.file as unknown as Blob, file.name);
            return form;
          },
        }),
      ),
    async remove(projectId, documentId) {
      await unwrap(
        client.DELETE("/api/v1/projects/{project_id}/documents/{document_id}", {
          params: doc(projectId, documentId),
        }),
      );
    },
    reprocess: (projectId, documentId) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/documents/{document_id}/reprocess", {
          params: doc(projectId, documentId),
        }),
      ),
    search: (projectId, query, k = 6) =>
      unwrap(
        client.POST("/api/v1/projects/{project_id}/search", {
          params: project(projectId),
          body: { query, k },
        }),
      ),
  };
}

/** Client-side pre-check for instant feedback; the server re-validates everything. */
export function precheckFile(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!ACCEPTED_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return `${file.name}: unsupported type. Use ${ACCEPTED_EXTENSIONS.join(", ")}.`;
  }
  if (file.size === 0) return `${file.name}: the file is empty.`;
  if (file.size > MAX_UPLOAD_BYTES) {
    return `${file.name}: larger than ${MAX_UPLOAD_BYTES / 1_000_000} MB.`;
  }
  return null;
}

export function isPending(doc: DocumentRead): boolean {
  return doc.status === "uploaded" || doc.status === "processing";
}

export function formatBytes(bytes: number): string {
  if (bytes < 1_000) return `${bytes} B`;
  if (bytes < 1_000_000) return `${(bytes / 1_000).toFixed(0)} KB`;
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}
