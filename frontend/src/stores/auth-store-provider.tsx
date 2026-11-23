"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import { useStore } from "zustand";

import { createAuthApi } from "@/features/auth/api";
import { type AuthState, type AuthStore, createAuthStore } from "./auth-store";

const AuthStoreContext = createContext<AuthStore | null>(null);

/**
 * One store per provider instance (the Zustand-recommended pattern for Next.js), never a module
 * singleton, so server renders can't share state. Tests pass a pre-built `store`.
 */
export function AuthStoreProvider({ children, store }: { children: ReactNode; store?: AuthStore }) {
  const [value] = useState(() => store ?? createAuthStore({ api: createAuthApi() }));
  return <AuthStoreContext.Provider value={value}>{children}</AuthStoreContext.Provider>;
}

export function useAuthStore<T>(selector: (state: AuthState) => T): T {
  const store = useContext(AuthStoreContext);
  if (!store) throw new Error("useAuthStore must be used inside <AuthStoreProvider>");
  return useStore(store, selector);
}
