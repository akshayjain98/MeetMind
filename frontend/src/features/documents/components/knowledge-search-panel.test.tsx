import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { SearchHit } from "../api";
import { fakeDocumentsApi } from "../test-helpers";
import { KnowledgeSearchPanel, sourceLabel } from "./knowledge-search-panel";

const hit = (o: Partial<SearchHit>): SearchHit => ({
  id: "k1",
  content: "Kafka consumers are idempotent.",
  source_type: "document",
  source_ref: "Messaging",
  document_id: "d1",
  document_name: "design.md",
  score: 0.8123,
  ...o,
});

describe("sourceLabel", () => {
  it("labels document and field hits", () => {
    expect(sourceLabel(hit({}))).toBe("design.md · Messaging");
    expect(sourceLabel(hit({ source_type: "project_field", source_ref: "implementation_details" }))).toBe(
      "Project · Implementation details",
    );
  });
});

describe("KnowledgeSearchPanel", () => {
  it("searches and lists hits with scores", async () => {
    const api = fakeDocumentsApi({ search: vi.fn(async () => [hit({})]) });
    const user = userEvent.setup();
    render(<KnowledgeSearchPanel projectId="p1" api={api} />);
    await user.type(screen.getByRole("textbox", { name: "Test question" }), "  kafka?  {Enter}");
    expect(api.search).toHaveBeenCalledWith("p1", "kafka?");
    const results = await screen.findByRole("list", { name: "Search results" });
    expect(results).toHaveTextContent("design.md · Messaging");
    expect(results).toHaveTextContent("0.81");
  });

  it("explains an empty result", async () => {
    const user = userEvent.setup();
    render(<KnowledgeSearchPanel projectId="p1" api={fakeDocumentsApi()} />);
    await user.type(screen.getByRole("textbox", { name: "Test question" }), "anything{Enter}");
    expect(await screen.findByText(/Nothing found/)).toBeInTheDocument();
  });
});
