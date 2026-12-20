import { expect, test } from "@playwright/test";

import { PASSWORD } from "./helpers";

const API = process.env.E2E_API_URL ?? "http://api.localhost";

// platform-admin signs in nowhere else in the suite (see SESSIONS in helpers.ts).
test("the API docs page signs in through Keycloak and calls the API", async ({ page, context }) => {
  await page.goto(`${API}/api/v1/docs/`);
  await page.getByRole("button", { name: "Authorize" }).first().click();
  const signIn = page.locator(".modal-ux .auth-container", { hasText: "docsSignIn" });

  const [popup] = await Promise.all([
    context.waitForEvent("page"),
    signIn.locator("button.authorize").click(),
  ]);
  await popup.locator("#username").fill("platform-admin");
  await popup.locator("#password").fill(PASSWORD);
  await popup.locator("#kc-login").click();
  // The popup closes once it has handed the code back to the docs page.
  await popup.waitForEvent("close");
  await expect(signIn.getByRole("button", { name: "Remove authorization" })).toBeVisible();
  await page.locator(".modal-ux").getByRole("button", { name: "Close" }).last().click();

  const me = page.locator("#operations-account-me_retrieve");
  await me.locator(".opblock-summary").click();
  await me.getByRole("button", { name: "Try it out" }).click();
  await me.getByRole("button", { name: "Execute" }).click();
  await expect(me.locator(".live-responses-table tbody .response-col_status").first()).toHaveText(
    "200",
  );
});
