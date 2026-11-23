import { expect, test } from "@playwright/test";

const ACCOUNT = { username: "alice", fullName: "Alice Doe", password: "correct horse battery" };

// Hidden <Activity> routes stay in the DOM, so stick to role-based locators (they skip hidden
// elements) or filter by visibility explicitly.
const passwordField = (page: import("@playwright/test").Page) =>
  page.getByLabel("Password").filter({ visible: true });

test("first run: register, navigate, sign out, sign back in", async ({ page, context }) => {
  await test.step("unauthenticated deep link redirects to login with next", async () => {
    await page.goto("/project");
    await expect(page).toHaveURL(/\/login\?next=%2Fproject$/);
    await expect(page.getByText("Create your local account")).toBeVisible();
  });

  await test.step("client validation blocks a weak password", async () => {
    await page.getByRole("textbox", { name: "Username" }).fill(ACCOUNT.username);
    await page.getByRole("textbox", { name: "Full name" }).fill(ACCOUNT.fullName);
    await passwordField(page).fill("short");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByText("Use at least 12 characters.")).toBeVisible();
  });

  await test.step("registration signs in and returns to the requested page", async () => {
    await passwordField(page).fill(ACCOUNT.password);
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/project$/);
    await expect(page.getByRole("heading", { name: "Project" })).toBeVisible();
    await expect(page.getByText(ACCOUNT.fullName)).toBeVisible();
  });

  await test.step("session cookie is httpOnly and SameSite=Strict", async () => {
    const cookie = (await context.cookies()).find((c) => c.name === "meetmind_session");
    expect(cookie).toMatchObject({ httpOnly: true, sameSite: "Strict" });
  });

  await test.step("navigation marks the active screen", async () => {
    const nav = page.getByRole("navigation", { name: "Main" });
    await nav.getByRole("link", { name: "Live meeting" }).click();
    await expect(page).toHaveURL(/\/meeting$/);
    await expect(nav.getByRole("link", { name: "Live meeting" })).toHaveAttribute("aria-current", "page");
  });

  await test.step("sign out returns to login and protects pages again", async () => {
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByText("Sign in to MeetMind")).toBeVisible();
    await page.goto("/profile");
    await expect(page).toHaveURL(/\/login\?next=%2Fprofile$/);
  });

  await test.step("wrong password shows a generic error", async () => {
    await page.getByRole("textbox", { name: "Username" }).fill(ACCOUNT.username);
    await passwordField(page).fill("not the password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByText("Invalid username or password.")).toBeVisible();
  });

  await test.step("correct password signs back in", async () => {
    await page.getByRole("textbox", { name: "Username" }).fill(ACCOUNT.username);
    await passwordField(page).fill(ACCOUNT.password);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/profile$/);
    await expect(page.getByRole("heading", { name: "Profile" })).toBeVisible();
  });
});

test("forged session cookie is rejected by the backend, not just the proxy", async ({ page, context }) => {
  await context.addCookies([
    { name: "meetmind_session", value: "forged", domain: "localhost", path: "/", httpOnly: true, sameSite: "Strict" },
  ]);
  await page.goto("/profile");
  // The proxy lets it through (cookie present); AuthGate's /me call gets a 401 and redirects.
  await expect(page).toHaveURL(/\/login\?next=%2Fprofile$/);
});

test("security headers are set", async ({ request }) => {
  const response = await request.get("/login");
  const headers = response.headers();
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["permissions-policy"]).toContain("microphone=(self)");
  expect(headers["x-powered-by"]).toBeUndefined();
});
