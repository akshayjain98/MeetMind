import type { Metadata } from "next";

import { MeetingScreen } from "@/features/meeting/components/meeting-screen";

export const metadata: Metadata = { title: "Live meeting" };

export default function MeetingPage() {
  return <MeetingScreen />;
}
