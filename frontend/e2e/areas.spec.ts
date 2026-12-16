import { expect, test } from "@playwright/test";

import { SESSIONS, signInAt } from "./helpers";

test.describe("public site", () => {
  test("anyone can open a gym's site @phone", async ({ page }) => {
    await page.goto("/g/ironworks");
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Ironworks Gym");
    await expect(page.getByRole("link", { name: "Member login" })).toBeVisible();
    await expect(page.getByText("Ngong Road, Nairobi")).toBeVisible();
  });

  test("signed-out pages don't fetch Keycloak in the background (CORS errors)", async ({
    page,
  }) => {
    const errors: string[] = [];
    page.on("console", (msg) => msg.type() === "error" && errors.push(msg.text()));
    page.on("requestfailed", (req) => errors.push(`${req.url()} ${req.failure()?.errorText}`));
    for (const path of ["/", "/g/ironworks"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
    }
    expect(errors.filter((e) => /CORS|auth\.localhost/.test(e))).toEqual([]);
  });

  // The page streams (Cache Components), so a late notFound() keeps the 200 status and
  // Next adds a noindex tag instead. See next/dist/docs/01-app/02-guides/streaming.md.
  test("an unknown gym shows not found and isn't indexed", async ({ page }) => {
    await page.goto("/g/no-such-gym");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Not found");
    await expect(page.locator('meta[name="robots"][content="noindex"]').first()).toBeAttached();
  });
});

test.describe("signing in lands each role in its own area", () => {
  test("gym admin goes to the admin dashboard", async ({ page }) => {
    await signInAt(page, "/g/ironworks/enter", "ironworks-admin");
    await expect(page).toHaveURL(/\/g\/ironworks\/admin$/);
    await expect(page.getByRole("navigation", { name: "Admin" })).toBeVisible();
  });

  test("member goes to their membership page", async ({ page }) => {
    await signInAt(page, "/g/ironworks/enter", "member");
    await expect(page).toHaveURL(/\/g\/ironworks\/me$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Welcome back");

    // Members log out from the cog menu, which asks first like every other logout.
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: "Log out" }).click();
    await page
      .getByRole("dialog", { name: "Log out?" })
      .getByRole("button", { name: "Log out" })
      .click();
    await expect(page).toHaveURL(/\/g\/ironworks$/);
  });

  test("instructor goes to their week", async ({ page }) => {
    await signInAt(page, "/g/ironworks/enter", "ironworks-coach");
    await expect(page).toHaveURL(/\/g\/ironworks\/staff$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("My week");
  });
});

test.describe("areas are closed to the wrong people", () => {
  test.describe("as a member", () => {
    test.use({ storageState: SESSIONS.member });

    test("a member can't open the admin area", async ({ page }) => {
      await page.goto("/g/ironworks/admin");
      await expect(page.getByRole("heading", { level: 1 })).toContainText("Not available to you");
    });
  });

  test.describe("as the ironworks admin", () => {
    test.use({ storageState: SESSIONS["ironworks-admin"] });

    test("an admin of one gym gets not found in another", async ({ page }) => {
      await page.goto("/g/kilimani/admin");
      await expect(page.getByRole("heading", { level: 1 })).toContainText("Not found");
    });
  });
});
