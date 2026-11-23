import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createAuthStore } from "@/stores/auth-store";
import { AuthStoreProvider } from "@/stores/auth-store-provider";
import { PROFILE, fakeAuthApi } from "@/test/fake-auth-api";

import { AuthGate } from "./auth-gate";

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

function renderGate(api = fakeAuthApi()) {
  const store = createAuthStore({ api, onLoggedOut: vi.fn() });
  render(
    <AuthStoreProvider store={store}>
      <AuthGate>
        <p>secret content</p>
      </AuthGate>
    </AuthStoreProvider>,
  );
}

describe("AuthGate", () => {
  beforeEach(() => {
    replace.mockReset();
    window.history.pushState({}, "", "/project?tab=docs");
  });

  it("renders children for an authenticated session", async () => {
    renderGate(fakeAuthApi({ me: vi.fn(async () => PROFILE) }));
    expect(await screen.findByText("secret content")).toBeInTheDocument();
    expect(replace).not.toHaveBeenCalled();
  });

  it("redirects anonymous users to login, preserving the target", async () => {
    renderGate();
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/login?next=%2Fproject%3Ftab%3Ddocs"));
    expect(screen.queryByText("secret content")).not.toBeInTheDocument();
  });

  it("offers a retry when the server is unreachable", async () => {
    renderGate(fakeAuthApi({ me: vi.fn(async () => Promise.reject(new Error("offline"))) }));
    expect(await screen.findByText("offline")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(screen.queryByText("secret content")).not.toBeInTheDocument();
  });
});
