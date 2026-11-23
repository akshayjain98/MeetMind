import { expect, test } from "@playwright/test";

import { deleteAllProjects, signIn, visibleLabel } from "./helpers";

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

test("profile: edit, save, persist, and keep unsaved drafts across navigation", async ({ page }) => {
  const nav = page.getByRole("navigation", { name: "Main" });
  await nav.getByRole("link", { name: "Profile" }).click();
  await expect(page.getByRole("heading", { name: "Profile", level: 1 })).toBeVisible();

  await test.step("fill and save", async () => {
    await page.getByRole("textbox", { name: "Full name" }).fill("Alice Q. Doe");
    await page.getByRole("textbox", { name: "Headline" }).fill("Senior Backend Engineer");
    await page.getByRole("spinbutton", { name: "Years of experience" }).fill("8.5");
    await page.getByRole("button", { name: "Add skill" }).click();
    await page.getByRole("textbox", { name: "Skill" }).fill("Python");
    await page.getByRole("button", { name: "Add responsibility" }).click();
    await page.getByRole("textbox", { name: "Responsibility 1" }).fill("System design");
    await page.getByRole("button", { name: "Add role" }).click();
    await page.getByRole("textbox", { name: "Company" }).fill("Acme");
    await page.getByRole("textbox", { name: "Title" }).fill("Tech Lead");
    await visibleLabel(page, "From").fill("2021-03");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Profile saved")).toBeVisible();
    await expect(page.getByText("All changes saved")).toBeVisible();
    // Header picks up the new name without a reload.
    await expect(page.getByRole("banner").getByText("Alice Q. Doe")).toBeVisible();
  });

  await test.step("values persist across a full reload", async () => {
    await page.reload();
    await expect(page.getByRole("textbox", { name: "Headline" })).toHaveValue("Senior Backend Engineer");
    await expect(page.getByRole("textbox", { name: "Skill" })).toHaveValue("Python");
    await expect(page.getByRole("textbox", { name: "Company" })).toHaveValue("Acme");
    await expect(visibleLabel(page, "From")).toHaveValue("2021-03");
  });

  await test.step("an unsaved draft survives in-app navigation", async () => {
    await page.getByRole("textbox", { name: "Professional summary" }).fill("Draft summary");
    await nav.getByRole("link", { name: "Project" }).click();
    await expect(page.getByRole("heading", { name: "Project", level: 1 })).toBeVisible();
    await nav.getByRole("link", { name: "Profile" }).click();
    await expect(page.getByRole("textbox", { name: "Professional summary" })).toHaveValue("Draft summary");
    await expect(page.getByText("Unsaved changes")).toBeVisible();
    await page.getByRole("button", { name: "Discard" }).click();
    await expect(page.getByRole("textbox", { name: "Professional summary" })).toHaveValue("");
  });
});

test("project: create, edit, list, delete", async ({ page }) => {
  await deleteAllProjects(page); // other specs share this database
  const nav = page.getByRole("navigation", { name: "Main" });
  await nav.getByRole("link", { name: "Project" }).click();
  await expect(page.getByText("No project yet")).toBeVisible();

  await test.step("create", async () => {
    await page.getByRole("link", { name: "New project" }).click();
    await expect(page.getByText(/relies most on: overview/)).toBeVisible();
    await page.getByRole("textbox", { name: "Project name" }).fill("Payments Platform");
    await page.getByRole("textbox", { name: "Your role" }).fill("Tech Lead");
    await page.getByRole("textbox", { name: "Overview" }).fill("Card payments for merchants.");
    await page.getByRole("textbox", { name: "Technologies" }).fill("Kafka");
    await page.keyboard.press("Enter");
    await page.getByRole("button", { name: "Add challenge" }).click();
    await page.getByRole("textbox", { name: "Challenge", exact: true }).fill("Double charges");
    await page.getByRole("button", { name: "Create project" }).click();
    await expect(page).toHaveURL(/\/project\/[0-9a-f-]{36}$/);
    await expect(page.getByRole("heading", { name: "Payments Platform", level: 1 })).toBeVisible();
    await expect(page.getByText("Kafka")).toBeVisible();
  });

  await test.step("rename", async () => {
    await page.getByRole("textbox", { name: "Project name" }).fill("Payments Core");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Project saved")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Payments Core", level: 1 })).toBeVisible();
  });

  await test.step("list refreshes on return", async () => {
    await nav.getByRole("link", { name: "Project" }).click();
    const list = page.getByRole("list", { name: "Projects" });
    await expect(list.getByText("Payments Core")).toBeVisible();
    await expect(list.getByText("Tech Lead")).toBeVisible();
  });

  await test.step("'New project' opens blank after a previous create", async () => {
    await page.getByRole("link", { name: "New project" }).click();
    await expect(page.getByRole("textbox", { name: "Project name" })).toHaveValue("");
    await nav.getByRole("link", { name: "Project" }).click();
  });

  await test.step("delete", async () => {
    await page.getByRole("list", { name: "Projects" }).getByText("Payments Core").click();
    await page.getByRole("button", { name: "Delete project" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("Project deleted")).toBeVisible();
    await expect(page).toHaveURL(/\/project$/);
    await expect(page.getByText("No project yet")).toBeVisible();
  });
});
