import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AskBox, focusAskInput } from "./ask-box";

describe("AskBox", () => {
  it("is focused by the hotkey helper and left with Escape", async () => {
    render(<AskBox onAsk={vi.fn()} />);
    const box = screen.getByRole("textbox", { name: "Look something up in your notes" });
    focusAskInput(document);
    expect(box).toHaveFocus();
    await userEvent.setup().keyboard("{Escape}");
    expect(box).not.toHaveFocus();
  });
});
