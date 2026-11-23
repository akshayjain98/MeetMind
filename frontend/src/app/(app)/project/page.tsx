import type { Metadata } from "next";

import { ComingSoon } from "@/components/common/coming-soon";

export const metadata: Metadata = { title: "Project" };

export default function Page() {
  return (
    <ComingSoon
      title="Project"
      description="Describe your project and upload its documentation."
      milestone={4}
    />
  );
}
