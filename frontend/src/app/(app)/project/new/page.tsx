import type { Metadata } from "next";

import { NewProjectScreen } from "@/features/projects/components/new-project-screen";

export const metadata: Metadata = { title: "New project" };

export default function NewProjectPage() {
  return <NewProjectScreen />;
}
