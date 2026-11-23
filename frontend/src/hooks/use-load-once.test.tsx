import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useLoadOnce } from "./use-load-once";

describe("useLoadOnce", () => {
  it("loads once and doesn't refetch on re-render", async () => {
    const loader = vi.fn(async () => 42);
    const { result, rerender } = renderHook(() => useLoadOnce(loader));
    await waitFor(() => expect(result.current.status).toBe("ready"));
    rerender();
    rerender();
    expect(loader).toHaveBeenCalledTimes(1);
    expect(result.current).toMatchObject({ status: "ready", data: 42 });
  });

  it("reports errors and retries on reload", async () => {
    const loader = vi
      .fn<() => Promise<string>>()
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValueOnce("ok");
    const { result } = renderHook(() => useLoadOnce(loader));
    await waitFor(() => expect(result.current).toMatchObject({ status: "error", error: "down" }));
    act(() => result.current.reload());
    await waitFor(() => expect(result.current).toMatchObject({ status: "ready", data: "ok" }));
  });
});
