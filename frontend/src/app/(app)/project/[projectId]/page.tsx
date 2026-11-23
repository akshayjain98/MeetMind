import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/common/load-states";

import { ProjectEditorRoute } from "./project-editor-route";

export const metadata: Metadata = { title: "Edit project" };

export default function EditProjectPage() {
  // The id is only known at request time, so the param read must sit behind Suspense
  // (Cache Components requirement for dynamic segments without generateStaticParams).
  return (
    <Suspense fallback={<LoadingBlock />}>
      <ProjectEditorRoute />
    </Suspense>
  );
}
