import { expect, test } from "@playwright/test";

import { gym, PASSWORD, SESSIONS, signInAt } from "./helpers";

test.describe("public site", () => {
  test("anyone can open a gym's site @phone", async ({ page }) => {
    await page.goto(gym("ironworks"));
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
    for (const path of ["/", gym("ironworks")]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
    }
    expect(errors.filter((e) => /CORS|auth\.localhost/.test(e))).toEqual([]);
  });

  // The page streams (Cache Components), so a late notFound() keeps the 200 status and
  // Next adds a noindex tag instead. See next/dist/docs/01-app/02-guides/streaming.md.
  test("an unknown gym shows not found and isn't indexed", async ({ page }) => {
    await page.goto(gym("no-such-gym"));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Not found");
    await expect(page.locator('meta[name="robots"][content="noindex"]').first()).toBeAttached();
  });
});

test.describe("gym addresses", () => {
  test("old /g/<slug> links go to the gym's own site", async ({ page }) => {
    await page.goto("/g/ironworks");
    await expect(page).toHaveURL(gym("ironworks"));
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Ironworks Gym");
  });

  test.describe("signed in", () => {
    test.use({ storageState: SESSIONS["ironworks-admin"] });

    // One sign-in on the platform counts on every gym's site, and the platform home sends
    // someone with one gym straight to it.
    test("the platform home opens your gym's site", async ({ page }) => {
      await page.goto("/");
      await expect(page).toHaveURL(gym("ironworks", "/admin"));
    });
  });
});

test.describe("signing in lands each role in its own area", () => {
  test("gym admin goes to the admin dashboard", async ({ page }) => {
    await signInAt(page, gym("ironworks", "/enter"), "ironworks-admin");
    await expect(page).toHaveURL(gym("ironworks", "/admin"));
    await expect(page.getByRole("navigation", { name: "Admin" })).toBeVisible();
  });

  test("member goes to their membership page", async ({ page }) => {
    await signInAt(page, gym("ironworks", "/enter"), "member");
    await expect(page).toHaveURL(gym("ironworks", "/me"));
    await expect(page.getByRole("heading", { level: 1 })).toContainText("Welcome back");

    // Members log out from the cog menu, which asks first like every other logout.
    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: "Log out" }).click();
    await page
      .getByRole("dialog", { name: "Log out?" })
      .getByRole("button", { name: "Log out" })
      .click();
    await expect(page).toHaveURL(gym("ironworks"));
  });

  test("instructor goes to their week, and Back doesn't undo the sign-in", async ({ page }) => {
    await page.goto(gym("ironworks"));
    await page.getByRole("link", { name: "Member login" }).click();
    await page.locator("#username").fill("ironworks-coach");
    await page.locator("#password").fill(PASSWORD);
    await page.locator("#kc-login").click();
    await expect(page).toHaveURL(gym("ironworks", "/staff"));
    await expect(page.getByRole("heading", { level: 1 })).toContainText("My week");

    // Back returns to Keycloak's page, which replays the finished sign-in: that lands in the
    // person's area again, not on an error.
    await page.goBack();
    await expect(page).toHaveURL(gym("ironworks", "/staff"));
    await expect(page.getByRole("heading", { level: 1 })).toContainText("My week");

    // The public site offers the way back in by role.
    await page.goto(gym("ironworks"));
    await page.getByRole("link", { name: "My week" }).first().click();
    await expect(page).toHaveURL(gym("ironworks", "/staff"));

    // Their own seeded classes and shifts (seed_dev), with the hours they're booked for. Next
    // week always has them; this week may be over (on a Sunday evening, say).
    await page.getByRole("link", { name: "Next week →" }).click();
    await expect(page.getByText("Hours scheduled")).toBeVisible();
    await expect(page.getByText("Next class")).toBeVisible();
    await expect(page.getByText("You").first()).toBeVisible();
  });
});

test.describe("areas are closed to the wrong people", () => {
  test.describe("as a member", () => {
    test.use({ storageState: SESSIONS.member });

    test("the public site shows a signed-in member the way to their area", async ({ page }) => {
      await page.goto(gym("ironworks"));
      await expect(page.getByRole("link", { name: "My membership", exact: true })).toBeVisible();
      await expect(page.getByRole("link", { name: "Go to My membership" })).toBeVisible();
      await expect(page.getByRole("link", { name: "Member login" })).toHaveCount(0);
    });

    test("a member can't open the admin area", async ({ page }) => {
      await page.goto(gym("ironworks", "/admin"));
      await expect(page.getByRole("heading", { level: 1 })).toContainText("Not available to you");
    });
  });

  test.describe("as the ironworks admin", () => {
    test.use({ storageState: SESSIONS["ironworks-admin"] });

    test("an admin of one gym gets not found in another", async ({ page }) => {
      await page.goto(gym("kilimani", "/admin"));
      await expect(page.getByRole("heading", { level: 1 })).toContainText("Not found");
    });
  });
});
