"use client";

import { useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuthStore } from "@/stores/auth-store-provider";

/** Renders children only for an authenticated session; otherwise redirects to /login. */
export function AuthGate({ children }: { children: ReactNode }) {
  const status = useAuthStore((s) => s.status);
  const error = useAuthStore((s) => s.error);
  const bootstrap = useAuthStore((s) => s.bootstrap);
  const router = useRouter();

  useEffect(() => {
    if (status === "idle") void bootstrap();
  }, [status, bootstrap]);

  useEffect(() => {
    if (status === "anonymous") {
      // Read the URL here instead of via usePathname(): this component wraps every page, and on
      // dynamic routes that hook is request-time data that would force the whole shell behind
      // Suspense during prerendering.
      const { pathname, search } = window.location;
      const target = `${pathname}${search}`;
      router.replace(target === "/" ? "/login" : `/login?next=${encodeURIComponent(target)}`);
    }
  }, [status, router]);

  if (status === "authenticated") return <>{children}</>;

  if (status === "error") {
    return (
      <div className="mx-auto w-full max-w-md p-6">
        <Alert variant="destructive">
          <AlertTitle>Couldn&apos;t load your session</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
        <Button className="mt-4" onClick={() => void bootstrap()}>
          Retry
        </Button>
      </div>
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4 p-6" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-10 w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  );
}
