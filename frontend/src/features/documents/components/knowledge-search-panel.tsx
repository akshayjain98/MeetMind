"use client";

import { SearchIcon } from "lucide-react";
import { type FormEvent, useMemo, useState } from "react";

import { FormSection } from "@/components/forms/section";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

import { type DocumentsApi, type SearchHit, createDocumentsApi } from "../api";

const FIELD_LABELS: Record<string, string> = {
  facts: "Key facts",
  overview: "Overview",
  contribution: "Contribution",
  architecture: "Architecture",
  implementation_details: "Implementation details",
  features: "Features",
  challenges: "Challenges",
};

export function sourceLabel(hit: SearchHit): string {
  if (hit.source_type === "project_field") {
    return `Project · ${FIELD_LABELS[hit.source_ref ?? ""] ?? hit.source_ref ?? "field"}`;
  }
  return [hit.document_name ?? "Document", hit.source_ref].filter(Boolean).join(" · ");
}

/** Lets the user check what the copilot will find for a given question. */
export function KnowledgeSearchPanel({ projectId, api: injected }: { projectId: string; api?: DocumentsApi }) {
  const api = useMemo(() => injected ?? createDocumentsApi(), [injected]);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [searching, setSearching] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setError(null);
    try {
      setHits(await api.search(projectId, query.trim()));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSearching(false);
    }
  }

  return (
    <FormSection
      title="Test retrieval"
      description="Ask a question the way an interviewer would, and see what evidence the copilot will find."
    >
      <form onSubmit={onSubmit} role="search" className="flex gap-2">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="e.g. How did you handle duplicate payments?"
          aria-label="Test question"
          maxLength={1000}
        />
        <Button type="submit" disabled={searching || !query.trim()}>
          <SearchIcon aria-hidden /> Search
        </Button>
      </form>
      {error && <p className="text-destructive text-sm">{error}</p>}
      {hits && hits.length === 0 && (
        <p className="text-muted-foreground text-sm">
          Nothing found. Add the relevant details to the project or upload a document.
        </p>
      )}
      {hits && hits.length > 0 && (
        <ol className="grid gap-3" aria-label="Search results">
          {hits.map((hit) => (
            <li key={hit.id} className="rounded-lg border p-3">
              <div className="mb-1 flex items-center justify-between gap-2">
                <span className="text-sm font-medium">{sourceLabel(hit)}</span>
                <Badge variant="outline" title="Cosine similarity">
                  {hit.score.toFixed(2)}
                </Badge>
              </div>
              <p className="text-muted-foreground line-clamp-4 text-sm whitespace-pre-line">{hit.content}</p>
            </li>
          ))}
        </ol>
      )}
    </FormSection>
  );
}
