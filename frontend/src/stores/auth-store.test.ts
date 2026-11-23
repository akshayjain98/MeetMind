import { describe, expect, it, vi } from "vitest";

import { PROFILE, fakeAuthApi } from "@/test/fake-auth-api";

import { createAuthStore } from "./auth-store";

describe("auth store", () => {
  it("bootstraps to authenticated when a session exists", async () => {
    const store = createAuthStore({ api: fakeAuthApi({ me: vi.fn(async () => PROFILE) }) });
    await store.getState().bootstrap();
    expect(store.getState()).toMatchObject({ status: "authenticated", profile: PROFILE });
  });

  it("bootstraps to anonymous without a session", async () => {
    const store = createAuthStore({ api: fakeAuthApi() });
    await store.getState().bootstrap();
    expect(store.getState()).toMatchObject({ status: "anonymous", profile: null });
  });

  it("shares one request between concurrent bootstraps", async () => {
    const api = fakeAuthApi();
    const store = createAuthStore({ api });
    await Promise.all([store.getState().bootstrap(), store.getState().bootstrap()]);
    expect(api.me).toHaveBeenCalledTimes(1);
  });

  it("records an error when the server is unreachable", async () => {
    const api = fakeAuthApi({ me: vi.fn(async () => Promise.reject(new Error("down"))) });
    const store = createAuthStore({ api });
    await store.getState().bootstrap();
    expect(store.getState()).toMatchObject({ status: "error", error: "down" });
  });

  it("login and register set the profile", async () => {
    const store = createAuthStore({ api: fakeAuthApi() });
    await store.getState().login({ username: "alice", password: "x" });
    expect(store.getState().status).toBe("authenticated");

    const store2 = createAuthStore({ api: fakeAuthApi() });
    await store2.getState().register({ username: "alice", full_name: "A", password: "x".repeat(12) });
    expect(store2.getState().profile).toEqual(PROFILE);
  });

  it("failed login leaves the store unauthenticated", async () => {
    const api = fakeAuthApi({ login: vi.fn(async () => Promise.reject(new Error("bad"))) });
    const store = createAuthStore({ api });
    await expect(store.getState().login({ username: "a", password: "b" })).rejects.toThrow("bad");
    expect(store.getState().status).toBe("idle");
  });

  it("logout clears state and navigates away even if the request fails", async () => {
    const onLoggedOut = vi.fn();
    const api = fakeAuthApi({
      me: vi.fn(async () => PROFILE),
      logout: vi.fn(async () => Promise.reject(new Error("offline"))),
    });
    const store = createAuthStore({ api, onLoggedOut });
    await store.getState().bootstrap();
    await expect(store.getState().logout()).rejects.toThrow("offline");
    expect(store.getState()).toMatchObject({ status: "anonymous", profile: null });
    expect(onLoggedOut).toHaveBeenCalledOnce();
  });
});
