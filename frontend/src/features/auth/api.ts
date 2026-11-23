import { ApiError } from "@/lib/api/errors";
import { type ApiClient, type Schemas, getApiClient, unwrap } from "@/lib/api/client";

export type Profile = Schemas["ProfileSummary"];
export type LoginInput = Schemas["LoginRequest"];
export type RegisterInput = Schemas["RegisterRequest"];

/** Auth operations the UI depends on. The store takes this interface, so tests can fake it. */
export interface AuthApi {
  isRegistered(): Promise<boolean>;
  /** Current profile, or `null` when not signed in. */
  me(): Promise<Profile | null>;
  login(input: LoginInput): Promise<Profile>;
  register(input: RegisterInput): Promise<Profile>;
  logout(): Promise<void>;
}

export function createAuthApi(client: ApiClient = getApiClient()): AuthApi {
  return {
    async isRegistered() {
      const body = await unwrap(client.GET("/api/v1/auth/status"));
      return body.registered;
    },
    async me() {
      try {
        return await unwrap(client.GET("/api/v1/auth/me"));
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    login: (input) => unwrap(client.POST("/api/v1/auth/login", { body: input })),
    register: (input) => unwrap(client.POST("/api/v1/auth/register", { body: input })),
    async logout() {
      await unwrap(client.POST("/api/v1/auth/logout"));
    },
  };
}
