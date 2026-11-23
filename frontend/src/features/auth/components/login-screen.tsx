"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { createAuthApi } from "@/features/auth/api";
import { safeNextPath } from "@/lib/safe-redirect";
import { useAuthStore } from "@/stores/auth-store-provider";

import { AuthForm, type AuthMode } from "./auth-form";

export function LoginScreen() {
  const router = useRouter();
  const next = safeNextPath(useSearchParams().get("next"));
  const login = useAuthStore((s) => s.login);
  const register = useAuthStore((s) => s.register);
  const [mode, setMode] = useState<AuthMode | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    const api = createAuthApi();
    (async () => {
      try {
        // Already signed in (valid cookie)? Skip the form.
        if (await api.me()) {
          router.replace(next);
          return;
        }
        const registered = await api.isRegistered();
        if (!cancelled) setMode(registered ? "login" : "register");
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [next, router]);

  if (error) {
    return (
      <Alert variant="destructive" className="max-w-sm">
        <AlertDescription>{error}</AlertDescription>
      </Alert>
    );
  }
  if (!mode) return <Skeleton className="h-80 w-full max-w-sm" aria-label="Loading" />;

  return (
    <AuthForm
      mode={mode}
      onLogin={login}
      onRegister={register}
      onSuccess={() => router.replace(next)}
    />
  );
}
