import type { Metadata } from "next";

import { ComingSoon } from "@/components/common/coming-soon";

export const metadata: Metadata = { title: "Profile" };

export default function Page() {
  return (
    <ComingSoon
      title="Profile"
      description="Define your experience, technical skills, responsibilities and preferred communication style."
      milestone={4}
    />
  );
}
