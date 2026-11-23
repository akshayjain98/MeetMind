import { expect, test } from "@playwright/test";

import { signIn } from "./helpers";

const NOTES = `# Ledger
Double-entry bookkeeping for every money movement.

# Messaging
Kafka events published through an outbox table. Consumers are idempotent.
`;

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

async function createProject(page: import("@playwright/test").Page, name: string): Promise<string> {
  const response = await page.request.post("/api/v1/projects", {
    data: { name, architecture: "Modular monolith deployed on Kubernetes." },
  });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

test("upload a document, watch it index, and retrieve from it", async ({ page }) => {
  const projectId = await createProject(page, "RAG Demo");
  await page.goto(`/project/${projectId}`);
  await expect(page.getByRole("heading", { name: "RAG Demo", level: 1 })).toBeVisible();

  await test.step("upload", async () => {
    await page.getByLabel("Upload documents").setInputFiles({
      name: "notes.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(NOTES),
    });
    const list = page.getByRole("list", { name: "Documents" });
    await expect(list.getByText("notes.md")).toBeVisible();
    await expect(list.getByText("Ready")).toBeVisible({ timeout: 15_000 });
    await expect(list.getByText(/2 chunks/)).toBeVisible();
  });

  await test.step("rejected type never reaches the server", async () => {
    await page.getByLabel("Upload documents").setInputFiles({
      name: "virus.exe",
      mimeType: "application/octet-stream",
      buffer: Buffer.from("MZ"),
    });
    await expect(page.getByText(/virus\.exe: unsupported type/)).toBeVisible();
  });

  await test.step("retrieval finds the document and the project fields", async () => {
    const question = page.getByRole("textbox", { name: "Test question" });
    await question.fill("How do Kafka consumers stay idempotent with the outbox?");
    await page.getByRole("button", { name: "Search" }).click();
    const results = page.getByRole("list", { name: "Search results" });
    await expect(results.getByText("notes.md · Messaging").first()).toBeVisible();

    await question.fill("modular monolith kubernetes");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(results.getByText("Project · Architecture").first()).toBeVisible();
  });

  await test.step("delete the document", async () => {
    await page.getByRole("button", { name: "Delete notes.md" }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: "Delete" }).click();
    await expect(page.getByText("No documents yet.")).toBeVisible();
  });
});

test("large uploads pass through the Next.js proxy intact", async ({ page }) => {
  // Above Next's default 10 MB proxy buffer; a silently truncated body would change size/hash.
  const projectId = await createProject(page, "Big Upload");
  const size = 12 * 1024 * 1024;
  const response = await page.request.post(`/api/v1/projects/${projectId}/documents`, {
    multipart: { file: { name: "big.txt", mimeType: "text/plain", buffer: Buffer.alloc(size, "a") } },
  });
  expect(response.status()).toBe(201);
  expect(((await response.json()) as { size_bytes: number }).size_bytes).toBe(size);
});
