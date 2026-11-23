"use client";

import { useParams } from "next/navigation";

import { ProjectEditorScreen } from "@/features/projects/components/project-editor-screen";

export function ProjectEditorRoute() {
  const { projectId } = useParams<{ projectId: string }>();
  return <ProjectEditorScreen key={projectId} projectId={projectId} />;
}
