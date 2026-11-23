"use client";

import { FileTextIcon, Loader2Icon, RotateCcwIcon, Trash2Icon, UploadIcon } from "lucide-react";
import { type DragEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { FormSection } from "@/components/forms/section";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import {
  ACCEPTED_EXTENSIONS,
  type DocumentRead,
  type DocumentsApi,
  createDocumentsApi,
  formatBytes,
  isPending,
  precheckFile,
} from "../api";

export const POLL_INTERVAL_MS = 1500;

interface DocumentsPanelProps {
  projectId: string;
  api?: DocumentsApi;
}

/**
 * Upload and track project documents. Processing happens in the background on the server, so the
 * list polls while anything is queued or processing. The poll lives in an effect, so it stops
 * automatically when this route is hidden by <Activity> and resumes when shown.
 */
export function DocumentsPanel({ projectId, api: injected }: DocumentsPanelProps) {
  const api = useMemo(() => injected ?? createDocumentsApi(), [injected]);
  const [docs, setDocs] = useState<DocumentRead[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(0);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(
    () =>
      api.list(projectId).then(
        (list) => {
          setDocs(list);
          setLoadError(null);
        },
        (err: unknown) => setLoadError(err instanceof Error ? err.message : String(err)),
      ),
    [api, projectId],
  );

  // Fetch on mount and on every re-show (fresh status after navigating back).
  useEffect(() => {
    void load();
  }, [load]);

  // Poll while anything is queued/processing. Re-armed after each response (docs changes).
  const pending = docs?.some(isPending) ?? false;
  useEffect(() => {
    if (!pending) return;
    const timer = setTimeout(() => void load(), POLL_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [pending, docs, load]);

  async function uploadFiles(files: File[]) {
    for (const file of files) {
      const problem = precheckFile(file);
      if (problem) {
        toast.error(problem);
        continue;
      }
      setUploading((n) => n + 1);
      try {
        const doc = await api.upload(projectId, file);
        setDocs((current) => [...(current ?? []), doc]);
      } catch (err) {
        toast.error(`${file.name}: ${err instanceof Error ? err.message : "upload failed"}`);
      } finally {
        setUploading((n) => n - 1);
      }
    }
  }

  async function remove(doc: DocumentRead) {
    try {
      await api.remove(projectId, doc.id);
      setDocs((current) => current?.filter((d) => d.id !== doc.id) ?? null);
      toast.success(`Deleted ${doc.original_filename}`);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Couldn't delete the document.");
    }
  }

  async function reprocess(doc: DocumentRead) {
    try {
      const updated = await api.reprocess(projectId, doc.id);
      setDocs((current) => current?.map((d) => (d.id === doc.id ? updated : d)) ?? null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Couldn't retry.");
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void uploadFiles(Array.from(event.dataTransfer.files));
  }

  return (
    <FormSection
      title="Documents"
      description="Design docs, READMEs, architecture notes. They're searched when answering questions."
    >
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          "flex flex-col items-center gap-2 rounded-lg border border-dashed p-6 text-center transition-colors",
          dragging && "border-primary bg-accent",
        )}
      >
        <UploadIcon className="text-muted-foreground size-6" aria-hidden />
        <p className="text-sm">Drop files here, or</p>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={uploading > 0}
          onClick={() => inputRef.current?.click()}
        >
          {uploading > 0 ? <Loader2Icon className="animate-spin" aria-hidden /> : null}
          {uploading > 0 ? "Uploading…" : "Choose files"}
        </Button>
        <p className="text-muted-foreground text-xs">
          {ACCEPTED_EXTENSIONS.join(", ")} · up to 20 MB each
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          hidden
          accept={ACCEPTED_EXTENSIONS.join(",")}
          aria-label="Upload documents"
          onChange={(e) => {
            const files = Array.from(e.target.files ?? []);
            e.target.value = ""; // allow re-selecting the same file
            void uploadFiles(files);
          }}
        />
      </div>

      {loadError && <p className="text-destructive text-sm">{loadError}</p>}
      {docs && docs.length === 0 && <p className="text-muted-foreground text-sm">No documents yet.</p>}
      {docs && docs.length > 0 && (
        <ul className="divide-y rounded-lg border" aria-label="Documents">
          {docs.map((doc) => (
            <li key={doc.id} className="flex flex-wrap items-center gap-3 p-3">
              <FileTextIcon className="text-muted-foreground size-4 shrink-0" aria-hidden />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{doc.original_filename}</p>
                <p className="text-muted-foreground text-xs">
                  {formatBytes(doc.size_bytes)}
                  {doc.status === "ready" &&
                    ` · ${doc.chunk_count} ${doc.chunk_count === 1 ? "chunk" : "chunks"}`}
                </p>
                {doc.status === "failed" && doc.error_message && (
                  <p className="text-destructive text-xs">{doc.error_message}</p>
                )}
              </div>
              <StatusBadge doc={doc} />
              {doc.status === "failed" && (
                <Button type="button" variant="ghost" size="sm" onClick={() => void reprocess(doc)}>
                  <RotateCcwIcon aria-hidden /> Retry
                </Button>
              )}
              <AlertDialog>
                <AlertDialogTrigger asChild>
                  <Button type="button" variant="ghost" size="icon" aria-label={`Delete ${doc.original_filename}`}>
                    <Trash2Icon aria-hidden />
                  </Button>
                </AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader>
                    <AlertDialogTitle>Delete {doc.original_filename}?</AlertDialogTitle>
                    <AlertDialogDescription>
                      The file and everything indexed from it will be removed.
                    </AlertDialogDescription>
                  </AlertDialogHeader>
                  <AlertDialogFooter>
                    <AlertDialogCancel>Cancel</AlertDialogCancel>
                    <AlertDialogAction variant="destructive" onClick={() => void remove(doc)}>
                      Delete
                    </AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            </li>
          ))}
        </ul>
      )}
    </FormSection>
  );
}

function StatusBadge({ doc }: { doc: DocumentRead }) {
  switch (doc.status) {
    case "uploaded":
      return <Badge variant="outline">Queued</Badge>;
    case "processing":
      return (
        <Badge variant="outline">
          <Loader2Icon className="animate-spin" aria-hidden /> Processing
        </Badge>
      );
    case "ready":
      return <Badge variant="secondary">Ready</Badge>;
    case "failed":
      return <Badge variant="destructive">Failed</Badge>;
  }
}
