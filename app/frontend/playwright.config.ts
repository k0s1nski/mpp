import { defineConfig, devices } from "@playwright/test";

// The suite mocks every /api call (see e2e/fixtures.ts), so it needs no backend.
// Run it in the pinned Playwright image: `make frontend-e2e` from the repository root.
export default defineConfig({
  testDir: "./e2e",
  // E2E_COVERAGE=1: write coverage/lcov.info once every test has run (ADR 0026, SonarQube Cloud).
  globalTeardown: "./e2e/coverage-report.ts",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:5173",
    timezoneId: "Europe/Paris",
    locale: "en-GB",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: "npm run dev -- --port 5173 --strictPort",
    url: "http://127.0.0.1:5173",
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
