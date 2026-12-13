import { defineConfig } from "@playwright/test";
const wikiqa = process.env.BURROW_TEST_WIKIQA === "1";
export default defineConfig({
  testDir: "apps/web/tests",
  workers: 1,
  timeout: 40000,
  use: {
    baseURL: wikiqa ? "http://127.0.0.1:5177" : "http://127.0.0.1:5173",
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.BURROW_CHROME
      ? { executablePath: process.env.BURROW_CHROME }
      : {},
  },
  webServer: wikiqa
    ? undefined
    : [
        {
          command:
            ".venv/bin/uvicorn burrow.app:app --app-dir apps/api --host 127.0.0.1 --port 8000",
          url: "http://127.0.0.1:8000/api/health",
          reuseExistingServer: !process.env.CI,
        },
        {
          command: "npm run dev",
          url: "http://127.0.0.1:5173",
          reuseExistingServer: !process.env.CI,
        },
      ],
});
