import type { Metadata } from "next";

import { ProjectListScreen } from "@/features/projects/components/project-list-screen";

export const metadata: Metadata = { title: "Project" };

export default function ProjectPage() {
  return <ProjectListScreen />;
}
