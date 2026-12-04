"use client";

import { Trash2Icon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { LoadError, LoadingBlock, PageHeader } from "@/components/common/load-states";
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
import { Button } from "@/components/ui/button";
import { DocumentsPanel } from "@/features/documents/components/documents-panel";
import { KnowledgeSearchPanel } from "@/features/documents/components/knowledge-search-panel";
import { PrepPanel } from "@/features/prep/components/prep-panel";
import { useLoadOnce } from "@/hooks/use-load-once";

import { type ProjectInput, type ProjectsApi, createProjectsApi } from "../api";
import { toFormValues } from "../form-model";
import { ProjectForm } from "./project-form";

/** Render with `key={projectId}` so switching projects never reuses another project's form state. */
export function ProjectEditorScreen({ projectId, api: injected }: { projectId: string; api?: ProjectsApi }) {
  const api = useMemo(() => injected ?? createProjectsApi(), [injected]);
  const router = useRouter();
  const state = useLoadOnce(() => api.get(projectId));
  const [name, setName] = useState<string | null>(null);

  async function save(payload: ProjectInput) {
    const saved = await api.update(projectId, payload);
    setName(saved.name);
    toast.success("Project saved");
    return saved;
  }

  async function remove() {
    try {
      await api.remove(projectId);
      toast.success("Project deleted");
      router.push("/project");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Couldn't delete the project.");
    }
  }

  if (state.status === "loading") return <LoadingBlock />;
  if (state.status === "error") {
    const notFound = state.error === "Project not found.";
    return notFound ? (
      <PageHeader title="Project not found" description="It may have been deleted." />
    ) : (
      <LoadError message={state.error} onRetry={state.reload} />
    );
  }

  const title = name ?? state.data.name;
  return (
    <div className="grid gap-6">
      <PageHeader title={title}>
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <Button variant="destructive">
              <Trash2Icon aria-hidden /> Delete project
            </Button>
          </AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>Delete “{title}”?</AlertDialogTitle>
              <AlertDialogDescription>
                This permanently deletes the project, its documents, and all meetings, transcripts
                and answers recorded for it.
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction variant="destructive" onClick={() => void remove()}>
                Delete
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </PageHeader>
      <ProjectForm mode="edit" initial={toFormValues(state.data)} onSave={save} />
      <DocumentsPanel projectId={projectId} />
      <PrepPanel projectId={projectId} />
      <KnowledgeSearchPanel projectId={projectId} />
    </div>
  );
}

