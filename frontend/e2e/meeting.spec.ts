import { type Page, expect, test } from "@playwright/test";

import { signIn } from "./helpers";

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

async function ensureProject(page: Page): Promise<string> {
  const response = await page.request.post("/api/v1/projects", { data: { name: `Meeting ${Date.now()}` } });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: string }).id;
}

async function startMeeting(page: Page, projectName: string, title: string) {
  await page.goto("/meeting");
  await page.getByRole("combobox", { name: "Project" }).click();
  await page.getByRole("option", { name: projectName }).click();
  await page.getByRole("textbox", { name: "Title" }).fill(title);
  await page.getByRole("button", { name: "Start meeting" }).click();
  await expect(page.getByRole("heading", { name: title })).toBeVisible();
}

const serverSeconds = async (card: import("@playwright/test").Locator) => {
  const text = (await card.getByText(/Server receiving · \d+ s/).textContent()) ?? "";
  return Number(/(\d+) s/.exec(text)?.[1] ?? 0);
};

test("capture mic + tab audio, stream to the server, survive navigation, end", async ({ page }) => {
  const projectId = await ensureProject(page);
  const projectName = ((await (await page.request.get(`/api/v1/projects/${projectId}`)).json()) as { name: string }).name;
  await startMeeting(page, projectName, "E2E round");

  const tab = page.getByRole("region", { name: "Meeting audio" });
  const mic = page.getByRole("region", { name: "Microphone" });

  await test.step("both sources are live and confirmed by the server", async () => {
    await expect(tab.getByText("Live")).toBeVisible();
    await expect(mic.getByText("Live")).toBeVisible();
    await expect(mic.getByText(/Server receiving/)).toBeVisible({ timeout: 10_000 });
    await expect(tab.getByText(/Server receiving/)).toBeVisible({ timeout: 10_000 });
    // Chromium's fake microphone plays a beep: the meter moves off the floor.
    await expect
      .poll(async () => Number(await mic.getByRole("meter").getAttribute("aria-valuenow")), { timeout: 10_000 })
      .toBeGreaterThan(-60);
  });

  await test.step("speech is transcribed live with speaker labels", async () => {
    const log = page.getByRole("log", { name: "Live transcript" });
    // The fake mic plays 1.5 s bursts; the scripted fake STT "hears" an interview question.
    await expect(log.getByText("How did you design the payments ledger?").first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(log.getByText("You").first()).toBeVisible();
  });

  await test.step("capture keeps running while on another screen", async () => {
    const before = await serverSeconds(mic);
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Profile" }).click();
    await expect(page.getByRole("link", { name: "Live meeting in progress" })).toBeVisible();
    await page.waitForTimeout(2_500);
    await page.getByRole("link", { name: "Live meeting in progress" }).click();
    await expect.poll(() => serverSeconds(mic), { timeout: 5_000 }).toBeGreaterThanOrEqual(before + 2);
  });

  await test.step("end the meeting", async () => {
    await page.getByRole("button", { name: "End meeting" }).click();
    await expect(page.getByText("Meeting ended")).toBeVisible();
    await expect(page.getByRole("link", { name: "Live meeting in progress" })).toHaveCount(0);
    const meetings = (await (await page.request.get(`/api/v1/projects/${projectId}/meetings`)).json()) as {
      status: string;
      title: string;
      settings: { sources: string[] };
    }[];
    expect(meetings[0]).toMatchObject({ status: "ended", title: "E2E round", settings: { sources: ["tab", "microphone"] } });
    const meetingId = ((await (await page.request.get(`/api/v1/projects/${projectId}/meetings`)).json()) as { id: string }[])[0]!.id;
    const transcript = (await (await page.request.get(`/api/v1/meetings/${meetingId}/transcript`)).json()) as {
      speaker_role: string;
      text: string;
    }[];
    expect(transcript.length).toBeGreaterThan(0);
    expect(transcript.some((s) => s.speaker_role === "user")).toBe(true);
    expect(transcript.some((s) => s.speaker_role === "interviewer")).toBe(true);
  });
});

test("a meeting ended from elsewhere stops the live view", async ({ page }) => {
  const projectId = await ensureProject(page);
  const projectName = ((await (await page.request.get(`/api/v1/projects/${projectId}`)).json()) as { name: string }).name;
  await startMeeting(page, projectName, "Remote end");
  await expect(page.getByRole("region", { name: "Microphone" }).getByText(/Server receiving/)).toBeVisible({
    timeout: 10_000,
  });

  const [meeting] = (await (await page.request.get(`/api/v1/projects/${projectId}/meetings`)).json()) as { id: string }[];
  expect((await page.request.post(`/api/v1/meetings/${meeting!.id}/end`)).status()).toBe(200);
  await expect(page.getByText("Meeting ended")).toBeVisible();
});
