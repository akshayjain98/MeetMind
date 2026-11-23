import type { Metadata } from "next";
import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { LoginScreen } from "@/features/auth/components/login-screen";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <main className="flex flex-1 flex-col items-center justify-center gap-6 p-6">
      <p className="text-2xl font-semibold tracking-tight">MeetMind</p>
      {/* useSearchParams() is request-time data, so it must sit behind Suspense. */}
      <Suspense fallback={<Skeleton className="h-80 w-full max-w-sm" />}>
        <LoginScreen />
      </Suspense>
    </main>
  );
}
