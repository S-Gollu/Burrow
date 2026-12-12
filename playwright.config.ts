import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "apps/web/tests",
  workers: 1,
  timeout: 40000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.BURROW_CHROME
      ? { executablePath: process.env.BURROW_CHROME }
      : {},
  },
  webServer: [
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
