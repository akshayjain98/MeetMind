import { describe, expect, it, vi } from "vitest";

import { hotkeyAction } from "./hotkeys";

function actions() {
  return { answerNow: vi.fn(), stop: vi.fn(), redo: vi.fn() };
}

describe("hotkeyAction", () => {
  it("maps single keys to actions", () => {
    const a = actions();
    hotkeyAction(new KeyboardEvent("keydown", { key: "a" }), a)?.();
    hotkeyAction(new KeyboardEvent("keydown", { key: "Escape" }), a)?.();
    hotkeyAction(new KeyboardEvent("keydown", { key: "S" }), a)?.();
    hotkeyAction(new KeyboardEvent("keydown", { key: "l" }), a)?.();
    expect(a.answerNow).toHaveBeenCalledOnce();
    expect(a.stop).toHaveBeenCalledOnce();
    expect(a.redo.mock.calls).toEqual([["shorter"], ["longer"]]);
  });

  it("ignores other keys, modifiers, repeats and typing", () => {
    const a = actions();
    expect(hotkeyAction(new KeyboardEvent("keydown", { key: "x" }), a)).toBeNull();
    expect(hotkeyAction(new KeyboardEvent("keydown", { key: "a", metaKey: true }), a)).toBeNull();
    expect(hotkeyAction(new KeyboardEvent("keydown", { key: "a", repeat: true }), a)).toBeNull();
    const input = document.createElement("input");
    document.body.append(input);
    const event = new KeyboardEvent("keydown", { key: "a", bubbles: true });
    let result: unknown = "unset";
    input.addEventListener("keydown", (e) => (result = hotkeyAction(e, a)));
    input.dispatchEvent(event);
    expect(result).toBeNull();
    input.remove();
  });
});
