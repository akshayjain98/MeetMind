import { act, render, renderHook, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EMPTY_ANSWERS } from "./answers";
import { GUIDE_SEEN_KEY, MiniAnswerView } from "./components/mini-answer-view";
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
  localStorage.clear();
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

  it("keeps the spoken answer in front when a lookup is typed after it", async () => {
    const onCancel = vi.fn();
    const onRedo = vi.fn();
    const answers = {
      ...EMPTY_ANSWERS,
      items: [
        answer({ id: "a1", status: "completed", question_text: "Why Kafka?", answer_text: "We needed replay." }),
        answer({
          id: "a2",
          origin: "typed",
          question_text: "p99 latency?",
          created_at: "2026-01-01T00:01:00Z",
          answer_text: "40 ms",
        }),
      ],
    };
    render(
      <MiniAnswerView answers={answers} reconnecting={false} onAnswerNow={vi.fn()} onCancel={onCancel} onRedo={onRedo} onAsk={vi.fn()} />,
    );
    expect(screen.getByText("We needed replay.")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Your lookup" })).toHaveTextContent("40 ms");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Stop/ })); // the lookup is the one still writing
    await user.click(screen.getByRole("button", { name: /Shorter/ })); // always the spoken answer
    expect(onCancel).toHaveBeenCalledWith("a2");
    expect(onRedo).toHaveBeenCalledWith("a1", "shorter");
  });

  it("waits for the first answer, and shows reconnecting", () => {
    render(<MiniAnswerView answers={EMPTY_ANSWERS} reconnecting onAnswerNow={vi.fn()} onCancel={vi.fn()} onRedo={vi.fn()} onAsk={vi.fn()} />);
    expect(screen.getByText(/Suggested answers appear here/)).toBeInTheDocument();
    expect(screen.getByText("Reconnecting…")).toBeInTheDocument();
    // Nothing can be sent meanwhile, so nothing pretends to be.
    expect(screen.getByRole("button", { name: /Answer now/ })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: "Look something up in your notes" })).toBeDisabled();
  });

  it("lays out a read-aloud answer one sentence per line, at the chosen size", () => {
    const answers = {
      ...EMPTY_ANSWERS,
      items: [answer({ status: "completed", answer_text: "We built it on Postgres.\nThe main reason was consistency." })],
    };
    render(
      <MiniAnswerView
        answers={answers}
        settings={{ mini_text_size: "huge", show_live_words: true }}
        reconnecting={false}
        onAnswerNow={vi.fn()}
        onCancel={vi.fn()}
        onRedo={vi.fn()}
        onAsk={vi.fn()}
      />,
    );
    expect(screen.getByText("Say this")).toBeInTheDocument();
    expect(screen.getByText("We built it on Postgres.")).toHaveClass("text-4xl");
    expect(screen.getByText("The main reason was consistency.")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Answer ready");
  });

  it("explains itself the first time, and remembers the guide was closed", async () => {
    const props = {
      answers: EMPTY_ANSWERS,
      reconnecting: false,
      onAnswerNow: vi.fn(),
      onCancel: vi.fn(),
      onRedo: vi.fn(),
      onAsk: vi.fn(),
    };
    const { unmount } = render(<MiniAnswerView {...props} />);
    expect(screen.getByRole("region", { name: "Quick guide" })).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Got it" }));
    expect(screen.queryByRole("region", { name: "Quick guide" })).not.toBeInTheDocument();
    expect(localStorage.getItem(GUIDE_SEEN_KEY)).toBe("1");
    unmount();
    render(<MiniAnswerView {...props} />);
    expect(screen.queryByRole("region", { name: "Quick guide" })).not.toBeInTheDocument();
    // ...but it's one click away.
    await userEvent.setup().click(screen.getByRole("button", { name: "How this window works" }));
    expect(screen.getByRole("region", { name: "Quick guide" })).toBeInTheDocument();
  });
});
