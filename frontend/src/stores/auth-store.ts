import { createStore } from "zustand/vanilla";

import type { AuthApi, LoginInput, Profile, RegisterInput } from "@/features/auth/api";

export type AuthStatus = "idle" | "loading" | "authenticated" | "anonymous" | "error";

export interface AuthState {
  status: AuthStatus;
  profile: Profile | null;
  error: string | null;
  /** Resolve the session once. Concurrent callers share one request. */
  bootstrap(): Promise<void>;
  login(input: LoginInput): Promise<Profile>;
  register(input: RegisterInput): Promise<Profile>;
  logout(): Promise<void>;
  /** Keep the header in sync after the profile is edited elsewhere. */
  setProfile(profile: Profile): void;
}

export interface AuthStoreDeps {
  api: AuthApi;
  /**
   * Called after logout. The default does a full page load, so no client state (including
   * routes kept alive by Cache Components' <Activity>) survives into the next session.
   */
  onLoggedOut?: () => void;
}

export type AuthStore = ReturnType<typeof createAuthStore>;

export function createAuthStore({ api, onLoggedOut }: AuthStoreDeps) {
  let inflight: Promise<void> | null = null;
  const afterLogout =
    onLoggedOut ??
    // Intentional full reload: per Next's Activity guidance, this is how logout clears all
    // preserved client state. A router push would keep hidden routes' state alive.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    (() => window.location.assign("/login"));

  return createStore<AuthState>()((set) => ({
    status: "idle",
    profile: null,
    error: null,

    bootstrap() {
      inflight ??= (async () => {
        set({ status: "loading", error: null });
        try {
          const profile = await api.me();
          set(
            profile
              ? { status: "authenticated", profile }
              : { status: "anonymous", profile: null },
          );
        } catch (err) {
          set({ status: "error", error: err instanceof Error ? err.message : String(err) });
        } finally {
          inflight = null;
        }
      })();
      return inflight;
    },

    async login(input) {
      const profile = await api.login(input);
      set({ status: "authenticated", profile, error: null });
      return profile;
    },

    async register(input) {
      const profile = await api.register(input);
      set({ status: "authenticated", profile, error: null });
      return profile;
    },

    setProfile(profile) {
      set({ profile });
    },

    async logout() {
      try {
        await api.logout();
      } finally {
        set({ status: "anonymous", profile: null });
        afterLogout();
      }
    },
  }));
}
