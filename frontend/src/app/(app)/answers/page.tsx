import type { Metadata } from "next";

import { ComingSoon } from "@/components/common/coming-soon";

export const metadata: Metadata = { title: "Suggested answers" };

export default function Page() {
  return (
    <ComingSoon
      title="Suggested answers"
      description="Review the answers suggested during your meetings."
      milestone={8}
    />
  );
}
