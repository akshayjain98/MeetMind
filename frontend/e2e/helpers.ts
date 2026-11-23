import { type Page, expect } from "@playwright/test";

export const ACCOUNT = { username: "alice", fullName: "Alice Doe", password: "correct horse battery" };

// Hidden <Activity> routes stay in the DOM: prefer role-based locators (they skip hidden
// elements) and filter label/placeholder locators by visibility.
export const visibleLabel = (page: Page, label: string | RegExp) =>
  page.getByLabel(label).filter({ visible: true });

/** Sign in through the UI, registering first if this database has no account yet. */
export async function signIn(page: Page) {
  await page.goto("/login");
  const register = page.getByText("Create your local account");
  const login = page.getByText("Sign in to MeetMind");
  await expect(register.or(login)).toBeVisible();
  await page.getByRole("textbox", { name: "Username" }).fill(ACCOUNT.username);
  if (await register.isVisible()) {
    await page.getByRole("textbox", { name: "Full name" }).fill(ACCOUNT.fullName);
    await visibleLabel(page, "Password").fill(ACCOUNT.password);
    await page.getByRole("button", { name: "Create account" }).click();
  } else {
    await visibleLabel(page, "Password").fill(ACCOUNT.password);
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

/** Delete every project of the signed-in user, so a test can start from the empty state. */
export async function deleteAllProjects(page: Page) {
  const response = await page.request.get("/api/v1/projects");
  for (const project of (await response.json()) as { id: string }[]) {
    expect((await page.request.delete(`/api/v1/projects/${project.id}`)).status()).toBe(204);
  }
}
