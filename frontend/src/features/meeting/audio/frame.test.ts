import { expect, it } from "vitest";

import { encodeAudioFrame } from "./frame";

const hex = (buffer: ArrayBuffer) =>
  Array.from(new Uint8Array(buffer), (b) => b.toString(16).padStart(2, "0")).join("");

it("matches the backend's pinned header layout byte for byte", () => {
  // Same vector as backend/tests/realtime/test_protocol.py::test_header_layout_is_little_endian_and_stable
  expect(hex(encodeAudioFrame("tab", 1, 2, Int16Array.from([0])))).toBe("010100000100000002000000" + "0000");
});

it("encodes samples little-endian after the 12-byte header", () => {
  const buffer = encodeAudioFrame("microphone", 0x01020304, 1_500.4, Int16Array.from([1, -2]));
  expect(hex(buffer)).toBe("01000000" + "04030201" + "dc050000" + "0100" + "feff");
});
