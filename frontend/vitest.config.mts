import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Component and unit tests. End-to-end tests live in e2e/ and run with Playwright.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["./vitest.setup.ts"],
    coverage: {
      provider: "v8",
      // What unit tests are for: the logic in src/lib and the shared components. Pages and
      // server actions are covered end to end by Playwright (e2e/), which this doesn't count.
      include: ["src/lib/**/*.{ts,tsx}", "src/components/**/*.{ts,tsx}"],
      exclude: ["**/*.test.{ts,tsx}", "src/lib/api-types.ts"],
      reporter: [["text", { skipFull: true }], "json-summary", "html"],
      // Floors, not goals: `npm run test:coverage` fails below them. Raise them as tests grow.
      thresholds: { 100: true },
    },
  },
});
