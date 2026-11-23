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

  it("invites questions when empty", () => {
    render(<AnswersPanel answers={EMPTY_ANSWERS} onCancel={vi.fn()} />);
    expect(screen.getByText(/a suggested answer appears here/)).toBeInTheDocument();
  });
});
