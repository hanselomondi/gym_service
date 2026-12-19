import { expect, type Page } from "@playwright/test";

const BASE = new URL(process.env.E2E_BASE_URL ?? "http://app.localhost");

/** A page on a gym's own site: gym("ironworks", "/admin") is http://ironworks.app.localhost/admin. */
export function gym(slug: string, path = "/"): string {
  return `${BASE.protocol}//${slug}.${BASE.host}${path}`;
}

/** Demo users from infra/keycloak/realm-gym-dev.json, seeded into gyms by `seed_dev`. */
export const PASSWORD = "dev-password-1";

/**
 * Saved sessions written by auth.setup.ts. Use them with `test.use({ storageState })` in
 * tests that only need to be signed in; tests about signing in itself use `signInAt`.
 *
 * Each user should do at most one real sign-in at a time across the whole run, or
 * Keycloak's brute-force protection locks them for a minute. So the sign-in tests run
 * after setup, and the logout test uses kilimani-admin, which nothing else signs in as.
 */
export const SESSIONS = {
  "ironworks-admin": "e2e/.auth/ironworks-admin.json",
  member: "e2e/.auth/member.json",
  "ironworks-desk": "e2e/.auth/ironworks-desk.json",
} as const;

/** Open `path` signed out, sign in on Keycloak's page, and wait to land back on the app. */
export async function signInAt(page: Page, path: string, username: string) {
  await page.goto(path);
  await page.locator("#username").fill(username);
  await page.locator("#password").fill(PASSWORD);
  await page.locator("#kc-login").click();
  await expect(page).not.toHaveURL(/\/realms\//);
}
