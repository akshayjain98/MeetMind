import type { AudioSourceName } from "./frame";

export type CaptureErrorCode =
  | "permission_denied"
  | "no_device"
  | "device_busy"
  | "no_tab_audio"
  | "cancelled"
  | "unsupported"
  | "unknown";

export class CaptureError extends Error {
  constructor(
    readonly source: AudioSourceName,
    readonly code: CaptureErrorCode,
    message: string,
  ) {
    super(message);
    this.name = "CaptureError";
  }
}

export interface MediaDevicesLike {
  getUserMedia(constraints: MediaStreamConstraints): Promise<MediaStream>;
  getDisplayMedia?(options: DisplayMediaStreamOptions): Promise<MediaStream>;
}

const MIC_CONSTRAINTS: MediaStreamConstraints = {
  audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  video: false,
};

// Chrome-specific hints aren't in the DOM typings yet. Video is required by the API; we ignore it.
const TAB_OPTIONS = {
  video: true,
  audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  preferCurrentTab: false,
  selfBrowserSurface: "exclude",
  systemAudio: "include",
  surfaceSwitching: "include",
} as DisplayMediaStreamOptions;

export async function captureMicrophone(devices: MediaDevicesLike | undefined): Promise<MediaStream> {
  if (!devices?.getUserMedia) {
    throw new CaptureError("microphone", "unsupported", "This browser can't capture audio here (HTTPS or localhost is required).");
  }
  try {
    return await devices.getUserMedia(MIC_CONSTRAINTS);
  } catch (err) {
    throw toCaptureError("microphone", err);
  }
}

export async function captureTab(devices: MediaDevicesLike | undefined): Promise<MediaStream> {
  if (!devices?.getDisplayMedia) {
    throw new CaptureError("tab", "unsupported", "This browser can't capture tab audio. Use a recent Chrome or Edge.");
  }
  let stream: MediaStream;
  try {
    stream = await devices.getDisplayMedia(TAB_OPTIONS);
  } catch (err) {
    throw toCaptureError("tab", err);
  }
  if (stream.getAudioTracks().length === 0) {
    stream.getTracks().forEach((t) => t.stop());
    throw new CaptureError(
      "tab",
      "no_tab_audio",
      "No audio was shared. Pick the meeting's browser tab and turn on “Share tab audio”.",
    );
  }
  return stream;
}

export function toCaptureError(source: AudioSourceName, err: unknown): CaptureError {
  const name = err instanceof Error || isDomException(err) ? (err as { name: string }).name : "";
  const what = source === "microphone" ? "microphone" : "screen/tab sharing";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return source === "tab"
        ? new CaptureError(source, "cancelled", "Tab sharing was cancelled or blocked.")
        : new CaptureError(
            source,
            "permission_denied",
            "Microphone access is blocked. Allow it from the address bar's site settings, then try again.",
          );
    case "NotFoundError":
    case "OverconstrainedError":
      return new CaptureError(source, "no_device", `No ${what} device was found.`);
    case "NotReadableError":
    case "AbortError":
      return new CaptureError(source, "device_busy", `The ${what} is in use by another application or failed to start.`);
    default:
      return new CaptureError(source, "unknown", `Couldn't start ${what}.`);
  }
}

function isDomException(err: unknown): boolean {
  return typeof err === "object" && err !== null && "name" in err;
}
