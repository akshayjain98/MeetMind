import { vi } from "vitest";

import type { AuthApi, Profile } from "@/features/auth/api";

export const PROFILE: Profile = {
  id: "00000000-0000-4000-8000-000000000001",
  username: "alice",
  full_name: "Alice Doe",
};

export function fakeAuthApi(overrides: Partial<AuthApi> = {}): AuthApi {
  return {
    isRegistered: vi.fn(async () => true),
    me: vi.fn(async () => null),
    login: vi.fn(async () => PROFILE),
    register: vi.fn(async () => PROFILE),
    logout: vi.fn(async () => undefined),
    ...overrides,
  };
}
