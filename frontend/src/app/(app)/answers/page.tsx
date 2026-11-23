import type { Metadata } from "next";

import { MeetingHistoryScreen } from "@/features/answers/components/meeting-history-screen";

export const metadata: Metadata = { title: "Answers" };

export default function AnswersPage() {
  return <MeetingHistoryScreen />;
}
