import { describe, expect, it } from "vitest";

import { CaptureError, captureMicrophone, captureTab, toCaptureError } from "./capture";

const domError = (name: string) => Object.assign(new Error(name), { name });

describe("toCaptureError", () => {
  it.each([
    ["microphone", "NotAllowedError", "permission_denied"],
    ["tab", "NotAllowedError", "cancelled"],
    ["microphone", "NotFoundError", "no_device"],
    ["microphone", "NotReadableError", "device_busy"],
    ["tab", "TypeError", "unknown"],
  ] as const)("%s %s → %s", (source, name, code) => {
    const err = toCaptureError(source, domError(name));
    expect(err).toBeInstanceOf(CaptureError);
    expect(err.code).toBe(code);
    expect(err.source).toBe(source);
  });
});

describe("capture helpers", () => {
  it("reports an insecure or unsupported context", async () => {
    await expect(captureMicrophone(undefined)).rejects.toMatchObject({ code: "unsupported" });
    await expect(captureTab({ getUserMedia: async () => new MediaStream() })).rejects.toMatchObject({
      code: "unsupported",
    });
  });
});
