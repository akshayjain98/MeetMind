"use client";

import { useParams } from "next/navigation";

import { MeetingReviewScreen } from "@/features/answers/components/meeting-review-screen";

export function MeetingReviewRoute() {
  const { meetingId } = useParams<{ meetingId: string }>();
  return <MeetingReviewScreen key={meetingId} meetingId={meetingId} />;
}
