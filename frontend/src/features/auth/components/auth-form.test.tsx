import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/errors";

import { AuthForm, validate } from "./auth-form";

function setup(mode: "login" | "register", overrides: Partial<React.ComponentProps<typeof AuthForm>> = {}) {
  const props = {
    mode,
    onLogin: vi.fn(async () => undefined),
    onRegister: vi.fn(async () => undefined),
    onSuccess: vi.fn(),
    ...overrides,
  };
  render(<AuthForm {...props} />);
  return { props, user: userEvent.setup() };
}

describe("validate", () => {
  it("enforces backend rules on registration", () => {
    expect(validate("register", { username: "a", full_name: " ", password: "short" })).toEqual({
      username: expect.any(String),
      full_name: expect.any(String),
      password: expect.any(String),
    });
    expect(validate("register", { username: "Alice", full_name: "Alice", password: "x".repeat(12) })).toEqual({});
  });

  it("only requires presence on login", () => {
    expect(validate("login", { username: "a", full_name: "", password: "b" })).toEqual({});
  });
});

describe("AuthForm", () => {
  it("shows client-side errors and doesn't submit invalid registration", async () => {
    const { props, user } = setup("register");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(screen.getByText("Use at least 12 characters.")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveAttribute("aria-invalid", "true");
    expect(props.onRegister).not.toHaveBeenCalled();
  });

  it("submits trimmed registration and reports success", async () => {
    const { props, user } = setup("register");
    await user.type(screen.getByLabelText("Username"), "  alice ");
    await user.type(screen.getByLabelText("Full name"), "Alice Doe");
    await user.type(screen.getByLabelText("Password"), "correct horse battery");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(props.onRegister).toHaveBeenCalledWith({
      username: "alice",
      full_name: "Alice Doe",
      password: "correct horse battery",
    });
    expect(props.onSuccess).toHaveBeenCalledOnce();
  });

  it("shows the server message, clears the password, and doesn't redirect on failure", async () => {
    const onLogin = vi.fn(async () => {
      throw new ApiError({ status: 401, code: "unauthenticated", message: "Invalid username or password." });
    });
    const { props, user } = setup("login", { onLogin });
    await user.type(screen.getByLabelText("Username"), "alice");
    await user.type(screen.getByLabelText("Password"), "wrong password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Invalid username or password.")).toBeInTheDocument();
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(props.onSuccess).not.toHaveBeenCalled();
  });

  it("shows server field errors next to the field", async () => {
    const onRegister = vi.fn(async () => {
      throw new ApiError({
        status: 422,
        code: "validation_error",
        message: "Request validation failed.",
        details: [{ loc: ["body", "username"], msg: "Username taken", type: "x" }],
      });
    });
    const { user } = setup("register", { onRegister });
    await user.type(screen.getByLabelText("Username"), "alice");
    await user.type(screen.getByLabelText("Full name"), "Alice");
    await user.type(screen.getByLabelText("Password"), "correct horse battery");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByText("Username taken")).toBeInTheDocument();
  });
});
