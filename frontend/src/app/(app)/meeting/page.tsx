import type { Metadata } from "next";

import { ComingSoon } from "@/components/common/coming-soon";

export const metadata: Metadata = { title: "Live meeting" };

export default function Page() {
  return (
    <ComingSoon
      title="Live meeting"
      description="Capture meeting audio and see suggested answers next to the live transcript."
      milestone={6}
    />
  );
}
