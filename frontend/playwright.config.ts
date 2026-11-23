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
