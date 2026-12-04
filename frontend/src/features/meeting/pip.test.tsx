import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EMPTY_ANSWERS } from "./answers";
import { MiniAnswerView } from "./components/mini-answer-view";
import { useMeetingHotkeys } from "./hotkeys";
import { MINI_WINDOW_SIZE, copyStyles, pipSupported, useMiniWindow } from "./pip";
import { answer } from "./test-fakes";

/** A stand-in for the Picture-in-Picture window: its own document, events, close(). */
function fakePipWindow() {
  const target = new EventTarget();
  const doc = document.implementation.createHTMLDocument("pip");
  return Object.assign(target, {
    document: doc,
    close: vi.fn(() => target.dispatchEvent(new Event("pagehide"))),
    focus: vi.fn(),
  }) as unknown as Window & { close: ReturnType<typeof vi.fn> };
}

function installPip() {
  const pip = fakePipWindow();
  const api = { window: null as Window | null, requestWindow: vi.fn().mockResolvedValue(pip) };
  window.documentPictureInPicture = api;
  return { api, pip };
}

afterEach(() => {
  delete window.documentPictureInPicture;
  document.head.querySelectorAll("style[data-test]").forEach((s) => s.remove());
  document.documentElement.className = "";
});

describe("copyStyles", () => {
  it("copies stylesheets, theme and font classes", () => {
    const style = document.createElement("style");
    style.dataset.test = "1";
    style.textContent = ".answer { color: red; }";
    document.head.append(style);
    document.documentElement.className = "dark font-vars";
    document.body.className = "bg-background";

    const to = document.implementation.createHTMLDocument("pip");
    copyStyles(document, to);
    expect(to.head.textContent).toContain(".answer {");
    expect(to.documentElement.className).toBe("dark font-vars");
    expect(to.body.className).toBe("bg-background");
    expect(to.title).toBe("MeetMind");
  });
});

describe("useMiniWindow", () => {
  it("is unsupported without the browser API", () => {
    expect(pipSupported()).toBe(false);
    const { result } = renderHook(() => useMiniWindow());
    expect(result.current.supported).toBe(false);
  });

  it("opens a styled window and forgets it when closed", async () => {
    const { api, pip } = installPip();
    document.documentElement.className = "dark";
    const { result } = renderHook(() => useMiniWindow());
    expect(result.current.supported).toBe(true);

    await act(() => result.current.open());
    expect(api.requestWindow).toHaveBeenCalledWith(MINI_WINDOW_SIZE);
    expect(result.current.window).toBe(pip);
    expect(pip.document.documentElement.className).toBe("dark");

    act(() => result.current.close());
    expect(pip.close).toHaveBeenCalled();
    expect(result.current.window).toBeNull();
  });

  it("notices the user closing the window", async () => {
    const { pip } = installPip();
    const { result } = renderHook(() => useMiniWindow());
    await act(() => result.current.open());
    act(() => {
      pip.dispatchEvent(new Event("pagehide"));
    });
    expect(result.current.window).toBeNull();
  });
});

describe("hotkeys in the mini window", () => {
  it("work when the mini window has focus", () => {
    const pip = fakePipWindow();
    const actions = { answerNow: vi.fn(), stop: vi.fn(), redo: vi.fn(), focusAsk: vi.fn() };
    renderHook(() => useMeetingHotkeys(true, actions, pip));
    pip.dispatchEvent(new KeyboardEvent("keydown", { key: "a", cancelable: true }));
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "l", cancelable: true }));
    expect(actions.answerNow).toHaveBeenCalledOnce();
    expect(actions.redo).toHaveBeenCalledWith("longer");
  });
});

describe("MiniAnswerView", () => {
  it("shows only the latest answer with its controls", async () => {
    const onAnswerNow = vi.fn();
    const onRedo = vi.fn();
    const answers = {
      ...EMPTY_ANSWERS,
      items: [
        answer({ id: "a1", status: "completed", answer_text: "Older answer" }),
        answer({
          id: "a2",
          status: "completed",
          question_text: "Why Kafka?",
          created_at: "2026-01-01T00:01:00Z",
          answer_text: "We needed replay.\n- consumers rebuild state",
        }),
      ],
    };
    render(
      <MiniAnswerView answers={answers} reconnecting={false} onAnswerNow={onAnswerNow} onCancel={vi.fn()} onRedo={onRedo} onAsk={vi.fn()} />,
    );
    expect(screen.getByText("We needed replay.")).toBeInTheDocument();
    expect(screen.queryByText("Older answer")).not.toBeInTheDocument();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Answer now/ }));
    await user.click(screen.getByRole("button", { name: /Shorter/ }));
    expect(onAnswerNow).toHaveBeenCalledOnce();
    expect(onRedo).toHaveBeenCalledWith("a2", "shorter");
  });

  it("waits for the first answer, and shows reconnecting", () => {
    render(<MiniAnswerView answers={EMPTY_ANSWERS} reconnecting onAnswerNow={vi.fn()} onCancel={vi.fn()} onRedo={vi.fn()} onAsk={vi.fn()} />);
    expect(screen.getByText(/Suggested answers appear here/)).toBeInTheDocument();
    expect(screen.getByText("Reconnecting…")).toBeInTheDocument();
  });
});
