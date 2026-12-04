import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { EMPTY_ANSWERS } from "../answers";
import { answer } from "../test-fakes";
import { AnswerCard } from "./answer-card";
import { AnswersPanel } from "./answers-panel";

describe("AnswerCard", () => {
  it("shows a streaming answer with a stop button", async () => {
    const onCancel = vi.fn();
    render(<AnswerCard answer={answer({ answer_text: "I designed the" })} prominent onCancel={onCancel} />);
    const card = screen.getByRole("article", { name: "Answer to: How did you build the ledger?" });
    expect(card).toHaveAttribute("aria-busy", "true");
    expect(card).toHaveTextContent("I designed the");
    await userEvent.setup().click(screen.getByRole("button", { name: "Stop this answer" }));
    expect(onCancel).toHaveBeenCalled();
  });

  it("shows missing information, sources and follow-up marker", () => {
    render(
      <AnswerCard
        answer={answer({
          status: "completed",
          answer_text: "Done.",
          parent_answer_id: "a0",
          missing_information: ["Exact throughput"],
          evidence: [{ knowledge_id: "k1", source: "Document: design.md — Ledger", excerpt: "Double-entry." }],
        })}
      />,
    );
    expect(screen.getByText("Follow-up")).toBeInTheDocument();
    expect(screen.getByText("Not in your profile or project notes:")).toBeInTheDocument();
    expect(screen.getByText("Exact throughput")).toBeInTheDocument();
    expect(screen.getByText("Based on 1 source")).toBeInTheDocument();
    expect(screen.getByText("Document: design.md — Ledger")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Stop this answer" })).not.toBeInTheDocument();
  });

  it("shows the opening line big and the talking points as a list", () => {
    render(
      <AnswerCard
        answer={answer({ status: "completed", answer_text: "We chose Postgres.\n- consistency\n- SQL reporting" })}
        prominent
      />,
    );
    expect(screen.getByText("We chose Postgres.")).toBeInTheDocument();
    const points = within(screen.getByRole("list", { name: "Talking points" })).getAllByRole("listitem");
    expect(points.map((p) => p.textContent)).toEqual(["consistency", "SQL reporting"]);
  });

  it("shows outline labels in bold", () => {
    render(
      <AnswerCard
        answer={answer({
          status: "completed",
          answer_text: "I'd shard by merchant.\n- Approach: one ledger per shard\n- Trade-off: cross-shard reports",
        })}
        prominent
      />,
    );
    const label = screen.getByText("Trade-off:");
    expect(label.tagName).toBe("SPAN");
    expect(label.parentElement).toHaveTextContent("Trade-off: cross-shard reports");
  });

  it("offers a line to say while the answer loads", () => {
    render(<AnswerCard answer={answer({ answer_text: "" })} prominent />);
    expect(screen.getByText("Say while it loads:")).toBeInTheDocument();
  });

  it("redoes a finished answer shorter or longer", async () => {
    const onRedo = vi.fn();
    render(<AnswerCard answer={answer({ status: "completed", answer_text: "Done." })} prominent onRedo={onRedo} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Shorter/ }));
    await user.click(screen.getByRole("button", { name: /Longer/ }));
    expect(onRedo.mock.calls).toEqual([["shorter"], ["longer"]]);
  });

  it("marks answers served from interview prep", () => {
    render(<AnswerCard answer={answer({ status: "completed", answer_text: "Done.", prepared_answer_id: "p1" })} />);
    expect(screen.getByText("Prepared")).toBeInTheDocument();
  });

  it("shows a typed lookup without spoken-answer controls", () => {
    render(
      <AnswerCard
        answer={answer({ origin: "typed", question_text: "p99 latency?", answer_text: "" })}
        prominent
        onRedo={vi.fn()}
      />,
    );
    expect(screen.getByText("You looked up:")).toBeInTheDocument();
    expect(screen.getByText("Looking it up…")).toBeInTheDocument();
    expect(screen.queryByText("Say while it loads:")).not.toBeInTheDocument();
  });

  it("explains failures", () => {
    render(<AnswerCard answer={answer({ status: "failed", error_message: "Model request timed out." })} />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText("Model request timed out.")).toBeInTheDocument();
  });
});

describe("AnswersPanel", () => {
  it("puts the newest answer first and prominent, earlier ones below", () => {
    const answers = {
      ...EMPTY_ANSWERS,
      items: [
        answer({ id: "a1", status: "completed", answer_text: "First" }),
        answer({ id: "a2", question_text: "Why Kafka?", created_at: "2026-01-01T00:01:00Z", answer_text: "Second" }),
      ],
    };
    render(<AnswersPanel answers={answers} onCancel={vi.fn()} />);
    const articles = screen.getAllByRole("article");
    expect(articles[0]).toHaveTextContent("Why Kafka?");
    expect(within(screen.getByRole("region", { name: "Earlier answers" })).getByText("First")).toBeInTheDocument();
  });

  it("asks for an answer now and redoes the latest answer", async () => {
    const onAnswerNow = vi.fn();
    const onRedo = vi.fn();
    const answers = { ...EMPTY_ANSWERS, items: [answer({ id: "a1", status: "completed", answer_text: "Done." })] };
    render(<AnswersPanel answers={answers} onCancel={vi.fn()} onAnswerNow={onAnswerNow} onRedo={onRedo} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Answer now/ }));
    await user.click(screen.getByRole("button", { name: /Longer/ }));
    expect(onAnswerNow).toHaveBeenCalledOnce();
    expect(onRedo).toHaveBeenCalledWith("a1", "longer");
  });

  it("sends a typed lookup and clears the box", async () => {
    const onAsk = vi.fn();
    render(<AnswersPanel answers={EMPTY_ANSWERS} onCancel={vi.fn()} onAsk={onAsk} />);
    const user = userEvent.setup();
    const box = screen.getByRole("textbox", { name: "Look something up in your notes" });
    await user.type(box, "  p99 latency? {Enter}");
    expect(onAsk).toHaveBeenCalledWith("p99 latency?");
    expect(box).toHaveValue("");
    await user.type(box, "x{Enter}"); // too short to send
    expect(onAsk).toHaveBeenCalledOnce();
  });

  it("invites questions when empty", () => {
    render(<AnswersPanel answers={EMPTY_ANSWERS} onCancel={vi.fn()} />);
    expect(screen.getByText(/a suggested answer appears here/)).toBeInTheDocument();
  });
});
