import { expect, test } from "@playwright/test";

import { signIn } from "./helpers";

const QUESTION = "How did you design the payments ledger?";

test.beforeEach(async ({ page }) => {
  await signIn(page);
});

test("interviewer question → streamed grounded answer → reviewed afterwards", async ({ page }) => {
  const name = `Ledger ${Date.now()}`;
  const created = await page.request.post("/api/v1/projects", {
    data: {
      name,
      overview: "Double-entry payments ledger processing card refunds for merchants.",
      architecture: "Event-driven services with an outbox table and idempotent consumers.",
    },
  });
  expect(created.status()).toBe(201);

  await page.goto("/meeting");
  await page.getByRole("combobox", { name: "Project" }).click();
  await page.getByRole("option", { name }).click();
  await page.getByRole("textbox", { name: "Title" }).fill("Copilot round");
  await page.getByRole("button", { name: "Start meeting" }).click();

  const answerCard = page.getByRole("article", { name: `Answer to: ${QUESTION}` });

  await test.step("the interviewer's question produces a suggested answer", async () => {
    await expect(answerCard).toBeVisible({ timeout: 20_000 });
    await expect(answerCard).toHaveAttribute("aria-busy", "false", { timeout: 10_000 });
    // Grounded in the project: the fake LLM quotes the top retrieved evidence. Check the answer
    // paragraph itself, not the sources list.
    const answerText = answerCard.locator("p").nth(1);
    await expect(answerText).toHaveText(/^(In that project|Sure\.)/);
    await expect(answerText).toContainText(/ledger|outbox|consumers/i);
    await expect(answerCard.getByText(/Based on \d+ source/)).toBeVisible();
  });

  await test.step("repeating the question doesn't generate another answer", async () => {
    // The scripted STT keeps "hearing" the same question every ~2.7 s.
    await page.waitForTimeout(6_000);
    await expect(page.getByRole("article", { name: `Answer to: ${QUESTION}` })).toHaveCount(1);
  });

  await test.step("a typed lookup is answered alongside, from the notes", async () => {
    await page.locator("body").click(); // focus the page, not a field
    await page.keyboard.press("/");
    const box = page.getByRole("textbox", { name: "Look something up in your notes" });
    await expect(box).toBeFocused();
    await box.fill("How is the ledger kept consistent?");
    await box.press("Enter");
    const lookup = page.getByRole("article", { name: "Answer to: How is the ledger kept consistent?" });
    await expect(lookup).toHaveAttribute("aria-busy", "false", { timeout: 10_000 });
    await expect(lookup.getByText("You looked up:")).toBeVisible();
    await expect(lookup.locator("p").nth(1)).toContainText(/ledger|outbox|consumers/i);
  });

  await test.step("the answer pops out into an always-on-top mini window", async () => {
    await page.getByRole("button", { name: "Pop out answers" }).click();
    await expect(page.getByRole("button", { name: "Close mini window" })).toBeVisible();
    // The mini window isn't a Playwright page: read it through the opener.
    const mini = () =>
      page.evaluate(() => {
        const doc = window.documentPictureInPicture?.window?.document;
        const card = doc?.querySelector("article");
        return {
          open: Boolean(doc),
          question: card?.getAttribute("aria-label") ?? null,
          lookup: doc?.querySelector('[aria-label="Your lookup"] article')?.getAttribute("aria-label") ?? null,
          // Styles were copied: the card is laid out as a grid, not default block layout.
          display: card ? doc!.defaultView!.getComputedStyle(card).display : null,
        };
      });
    // The spoken answer stays in front; the lookup made after it shows underneath.
    await expect.poll(mini).toEqual({
      open: true,
      question: `Answer to: ${QUESTION}`,
      lookup: "Answer to: How is the ledger kept consistent?",
      display: "grid",
    });
  });

  await test.step("end and review", async () => {
    await page.getByRole("button", { name: "End meeting" }).click();
    // The mini window goes with the meeting.
    await expect.poll(() => page.evaluate(() => window.documentPictureInPicture?.window ?? null)).toBeNull();
    await page.getByRole("link", { name: "Review its answers" }).click();
    await expect(page.getByRole("heading", { name: "Copilot round", level: 1 })).toBeVisible();
    const qa = page.getByRole("region", { name: "Questions and answers" });
    await expect(qa.getByRole("article", { name: `Answer to: ${QUESTION}` })).toBeVisible();
    await expect(page.getByRole("log", { name: "Live transcript" }).getByText(QUESTION).first()).toBeVisible();

    await page.getByRole("link", { name: "All meetings" }).click();
    const meetings = page.getByRole("list", { name: "Meetings" });
    await expect(meetings.getByText("Copilot round").first()).toBeVisible();
    await expect(meetings.getByText("2 answers", { exact: true }).first()).toBeVisible(); // + the lookup
  });
});
