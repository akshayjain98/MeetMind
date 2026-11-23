"use client";

import { useRouter } from "next/navigation";
import { useMemo } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/common/load-states";

import { type ProjectInput, type ProjectsApi, createProjectsApi } from "../api";
import { EMPTY_PROJECT } from "../form-model";
import { ProjectForm } from "./project-form";

export function NewProjectScreen({ api: injected }: { api?: ProjectsApi }) {
  const api = useMemo(() => injected ?? createProjectsApi(), [injected]);
  const router = useRouter();

  async function create(payload: ProjectInput) {
    const saved = await api.create(payload);
    toast.success("Project created");
    router.replace(`/project/${saved.id}`);
    return saved;
  }

  return (
    <div className="grid gap-6">
      <PageHeader
        title="New project"
        description="You can upload documents once the project is created."
      />
      <ProjectForm mode="create" initial={EMPTY_PROJECT} onSave={create} />
    </div>
  );
}
