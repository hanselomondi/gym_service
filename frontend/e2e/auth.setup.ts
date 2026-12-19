import { test as setup } from "@playwright/test";

import { gym, SESSIONS, signInAt } from "./helpers";

/**
 * Sign in once per user and save the session for tests that only need to be signed in.
 * Keycloak's brute-force protection locks a user who signs in from several browsers at
 * the same moment, which is what parallel workers each doing a real login looks like.
 */
for (const [username, file] of Object.entries(SESSIONS)) {
  setup(`sign in as ${username}`, async ({ page }) => {
    await signInAt(page, gym("ironworks", "/enter"), username);
    await page.context().storageState({ path: file });
  });
}
