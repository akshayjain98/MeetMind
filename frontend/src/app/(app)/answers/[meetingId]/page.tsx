import type { Metadata } from "next";
import { Suspense } from "react";

import { LoadingBlock } from "@/components/common/load-states";

import { MeetingReviewRoute } from "./meeting-review-route";

export const metadata: Metadata = { title: "Meeting answers" };

export default function MeetingAnswersPage() {
  // Request-time param: must sit behind Suspense (Cache Components, no generateStaticParams).
  return (
    <Suspense fallback={<LoadingBlock />}>
      <MeetingReviewRoute />
    </Suspense>
  );
}
