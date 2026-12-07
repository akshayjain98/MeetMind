import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type CopilotSettings, type SettingsApi, DEFAULT_SETTINGS } from "../api";
import { resetSettingsStore, useCopilotSettings } from "../store";
import { SettingsScreen } from "./settings-screen";

function fakeApi(overrides: Partial<SettingsApi> = {}): SettingsApi {
  let saved = DEFAULT_SETTINGS;
  return {
    get: vi.fn(async () => saved),
    update: vi.fn(async (change: Partial<CopilotSettings>) => (saved = { ...saved, ...change })),
    ...overrides,
  };
}

function Probe() {
  const settings = useCopilotSettings(fakeApi());
  return <p data-testid="probe">{settings.mini_text_size}</p>;
}

afterEach(() => resetSettingsStore());

describe("SettingsScreen", () => {
  it("shows the current choices and saves a new one straight away", async () => {
    const api = fakeApi();
    render(
      <>
        <SettingsScreen api={api} />
        <Probe />
      </>,
    );
    const balanced = await screen.findByRole("radio", { name: /Balanced/ });
    expect(balanced).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("radio", { name: /Read aloud/ })).toHaveAttribute("aria-checked", "true");

    const user = userEvent.setup();
    await user.click(screen.getByRole("radio", { name: /Fastest/ }));
    expect(api.update).toHaveBeenCalledWith({ answer_speed: "fastest" });
    expect(screen.getByRole("radio", { name: /Fastest/ })).toHaveAttribute("aria-checked", "true");

    // An open meeting (anything using the shared settings) sees the change at once.
    await user.click(screen.getByRole("radio", { name: /Huge/ }));
    await waitFor(() => expect(screen.getByTestId("probe")).toHaveTextContent("huge"));

    await user.click(screen.getByRole("switch"));
    await waitFor(() => expect(api.update).toHaveBeenLastCalledWith({ show_live_words: false }));
  });

  it("puts the old choice back if saving fails", async () => {
    const api = fakeApi({ update: vi.fn(async () => Promise.reject(new Error("Server down"))) });
    render(<SettingsScreen api={api} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /Talking points/ }));
    await waitFor(() =>
      expect(screen.getByRole("radio", { name: /Read aloud/ })).toHaveAttribute("aria-checked", "true"),
    );
  });

  it("saves quick changes in order, and a failed one doesn't undo the others", async () => {
    const replies: Array<(ok: boolean) => void> = [];
    let saved = DEFAULT_SETTINGS;
    const api = fakeApi({
      update: vi.fn(
        (change: Partial<CopilotSettings>) =>
          new Promise<CopilotSettings>((resolve, reject) =>
            replies.push((ok) => (ok ? resolve((saved = { ...saved, ...change })) : reject(new Error("Server down")))),
          ),
      ),
    });
    render(<SettingsScreen api={api} />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: /Talking points/ }));
    await user.click(screen.getByRole("radio", { name: /Huge/ }));
    // One at a time: the second waits for the first.
    expect(api.update).toHaveBeenCalledTimes(1);

    replies[0]!(false); // the style fails...
    await waitFor(() => expect(api.update).toHaveBeenCalledTimes(2));
    expect(screen.getByRole("radio", { name: /Read aloud/ })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("radio", { name: /Huge/ })).toHaveAttribute("aria-checked", "true"); // ...the size stays

    replies[1]!(true);
    await waitFor(() => expect(saved.mini_text_size).toBe("huge"));
    expect(screen.getByRole("radio", { name: /Huge/ })).toHaveAttribute("aria-checked", "true");
    expect(api.update).toHaveBeenLastCalledWith({ mini_text_size: "huge" });
  });
});
