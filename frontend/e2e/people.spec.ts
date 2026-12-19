import { expect, test } from "@playwright/test";

import { gym, SESSIONS, signInAt } from "./helpers";

test.describe("people, as the ironworks admin", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("opening a person's details, and cancelling a deactivation changes nothing", async ({
    page,
  }) => {
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("link", { name: /Wanjiku Kamau/ }).click();

    const panel = page.getByRole("region", { name: "Details for Wanjiku Kamau" });
    await expect(panel).toBeVisible();
    await expect(panel.getByText("Active", { exact: true }).first()).toBeVisible();

    await panel.getByRole("button", { name: "Deactivate" }).click();
    const dialog = page.getByRole("dialog", { name: "Deactivate Wanjiku Kamau?" });
    await expect(dialog).toContainText("You can reactivate them later");
    await dialog.getByRole("button", { name: "Cancel" }).click();

    await expect(dialog).toBeHidden();
    // The first pill is the person's own status; a membership pill may follow it.
    await expect(panel.getByText("Active", { exact: true }).first()).toBeVisible();
  });

  test("the role filter narrows the list", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/people?role=instructor"));
    await expect(page.getByRole("link", { name: /Brian Mwangi/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /Wanjiku Kamau/ })).toHaveCount(0);
  });
});

test("logging out ends the Keycloak session too", async ({ page }) => {
  await signInAt(page, gym("kilimani", "/enter"), "kilimani-admin");

  // It asks first; cancelling keeps you signed in.
  await page.getByRole("button", { name: "Log out" }).click();
  const dialog = page.getByRole("dialog", { name: "Log out?" });
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
  await expect(page).toHaveURL(gym("kilimani", "/admin"));

  await page.getByRole("button", { name: "Log out" }).click();
  await dialog.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(gym("kilimani"));

  // Without a Keycloak logout this would sign straight back in; it must ask for a password.
  await page.goto(gym("kilimani", "/enter"));
  await expect(page.locator("#password")).toBeVisible();
});
