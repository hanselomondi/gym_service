import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against a running stack, signing in through Keycloak as the demo users.
 * Default target is the production-like local stack:
 *
 *   docker compose -f compose.deployed.yml up -d --build
 *   docker compose -f compose.deployed.yml run --rm api python manage.py seed_dev
 *   make -C frontend e2e
 *
 * Point E2E_BASE_URL elsewhere (e.g. http://localhost:3000 for `npm run dev`) to test that instead.
 */
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  retries: process.env.CI ? 1 : 0,
  // A freshly started stack (cold Next server, Keycloak compiling its theme) can take
  // longer than the 5 s default for the first pages.
  expect: { timeout: 10_000 },
  // In CI: annotations on the pull request, a readable log, and an HTML report that the
  // workflow uploads when something fails.
  reporter: process.env.CI ? [["github"], ["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://app.localhost",
    trace: "retain-on-failure",
  },
  projects: [
    // Signs each user in once and saves the session (see e2e/helpers.ts for why).
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, dependencies: ["setup"] },
    { name: "phone", use: { ...devices["Pixel 7"] }, grep: /@phone/ },
  ],
});
