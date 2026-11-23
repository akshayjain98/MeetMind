import fs from "node:fs";
import path from "node:path";

import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against the real stack: a production build of the frontend plus the real
 * FastAPI backend on a dedicated, freshly reset `meetmind_e2e` database. Ports 3100/8100 avoid
 * clashing with dev servers on 3000/8000.
 */
const FRONTEND_PORT = 3100;
const BACKEND_PORT = 8100;
const FRONTEND_URL = `http://localhost:${FRONTEND_PORT}`;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;
const E2E_DATABASE_URL =
  process.env.MEETMIND_E2E_DATABASE_URL ??
  "postgresql+asyncpg://meetmind:meetmind@127.0.0.1:5433/meetmind_e2e";
const backendDir = path.resolve(__dirname, "../backend");

/**
 * Fake microphone input: 1.5 s tone bursts separated by 1.2 s of silence, looped by Chromium.
 * The backend's voice-activity detection turns each burst into an utterance. Chromium's default
 * fake beep is too short to count as speech.
 */
function writeSpeechBurstsWav(file: string): string {
  const rate = 48_000;
  const pattern = [
    { ms: 1_200, on: false },
    { ms: 1_500, on: true },
  ];
  const samples: number[] = [];
  for (const { ms, on } of pattern) {
    for (let i = 0; i < (rate * ms) / 1000; i++) {
      samples.push(on ? Math.round(0.3 * 32767 * Math.sin((2 * Math.PI * 440 * i) / rate)) : 0);
    }
  }
  const data = Buffer.alloc(samples.length * 2);
  samples.forEach((v, i) => data.writeInt16LE(v, i * 2));
  const header = Buffer.alloc(44);
  header.write("RIFF", 0);
  header.writeUInt32LE(36 + data.length, 4);
  header.write("WAVEfmt ", 8);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20); // PCM
  header.writeUInt16LE(1, 22); // mono
  header.writeUInt32LE(rate, 24);
  header.writeUInt32LE(rate * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write("data", 36);
  header.writeUInt32LE(data.length, 40);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, Buffer.concat([header, data]));
  return file;
}
const FAKE_MIC_WAV = writeSpeechBurstsWav(path.resolve(__dirname, "test-results/.fixtures/speech-bursts.wav"));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false, // one local account per database: tests share state
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: FRONTEND_URL,
    trace: "retain-on-failure",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        // Fake microphone (a beep) and auto-accepted tab capture, so the real audio pipeline runs.
        permissions: ["microphone"],
        launchOptions: {
          args: [
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            `--use-file-for-fake-audio-capture=${FAKE_MIC_WAV}`,
            "--auto-accept-this-tab-capture",
          ],
        },
      },
    },
  ],
  webServer: [
    {
      name: "backend",
      cwd: backendDir,
      command:
        `uv run python -m scripts.reset_db ${E2E_DATABASE_URL} && ` +
        `uv run uvicorn --factory app.main:create_app --host 127.0.0.1 --port ${BACKEND_PORT}`,
      url: `${BACKEND_URL}/api/v1/health/ready`,
      reuseExistingServer: false, // always start on a freshly reset database
      timeout: 60_000,
      env: {
        MEETMIND_ENVIRONMENT: "test",
        MEETMIND_DATABASE_URL: E2E_DATABASE_URL,
        MEETMIND_ALLOWED_ORIGINS: FRONTEND_URL,
        MEETMIND_SECRET_KEY: "e2e-only-secret-key-not-for-real-use-0123456789",
        MEETMIND_DATA_DIR: path.join(backendDir, "data-e2e"),
        MEETMIND_LOG_LEVEL: "WARNING",
        // Offline deterministic embeddings, so e2e needs no API key.
        MEETMIND_EMBEDDING_PROVIDER: "hash",
        MEETMIND_EMBEDDING_DIMENSIONS: "256",
        // Deterministic STT and LLM, so e2e needs no API key. The fake STT "hears" this
        // interview question for every utterance; the fake LLM answers from retrieved evidence.
        MEETMIND_STT_PROVIDER: "fake",
        MEETMIND_STT_FAKE_SCRIPT: "How did you design the payments ledger?",
        MEETMIND_LLM_PROVIDER: "fake",
      },
    },
    {
      name: "frontend",
      command: `npm run build && npx next start --port ${FRONTEND_PORT}`,
      url: FRONTEND_URL + "/login",
      reuseExistingServer: false,
      timeout: 180_000,
      // Rewrites are resolved at build time, so the backend URL must be set for the build too.
      env: {
        MEETMIND_BACKEND_URL: BACKEND_URL,
        // The meeting WebSocket connects to the backend directly (baked in at build time).
        NEXT_PUBLIC_MEETMIND_WS_URL: `ws://127.0.0.1:${BACKEND_PORT}`,
      },
    },
  ],
});
