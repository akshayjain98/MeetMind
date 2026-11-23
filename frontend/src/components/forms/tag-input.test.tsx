import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { TagInput } from "./tag-input";

function Harness({ initial = [] as string[] }) {
  const [tags, setTags] = useState(initial);
  return (
    <>
      <TagInput id="t" value={tags} onChange={setTags} />
      <output data-testid="value">{JSON.stringify(tags)}</output>
    </>
  );
}

const value = () => JSON.parse(screen.getByTestId("value").textContent ?? "[]") as string[];

describe("TagInput", () => {
  it("adds tags on Enter and comma, trimming and ignoring duplicates", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const input = screen.getByRole("textbox");
    await user.type(input, " FastAPI {Enter}Kafka,fastapi{Enter}{Enter}");
    expect(value()).toEqual(["FastAPI", "Kafka"]);
    expect(input).toHaveValue("");
  });

  it("removes via button and via Backspace on empty input", async () => {
    const user = userEvent.setup();
    render(<Harness initial={["A", "B", "C"]} />);
    await user.click(screen.getByRole("button", { name: "Remove B" }));
    expect(value()).toEqual(["A", "C"]);
    await user.type(screen.getByRole("textbox"), "{Backspace}");
    expect(value()).toEqual(["A"]);
  });

  it("commits a pending tag on blur", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.type(screen.getByRole("textbox"), "Go");
    await user.tab();
    expect(value()).toEqual(["Go"]);
  });
});
