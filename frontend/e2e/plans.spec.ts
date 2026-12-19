import { expect, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

/**
 * Plans and memberships end to end, on the `seed_dev` data: ironworks sells Standard,
 * Student, Family of 4 and Day pass, and Wanjiku Kamau ("member") is on Standard.
 */

test.describe("plans, as the ironworks admin", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("create a plan, change its price after confirming, then retire it", async ({ page }) => {
    // A new name per run, so reruns never meet "a plan with this name already exists".
    const name = `Weekend ${Date.now().toString().slice(-6)}`;
    await page.goto(gym("ironworks", "/admin/plans"));

    await page.getByRole("button", { name: "New plan" }).click();
    const form = page.getByRole("dialog", { name: "New plan" });
    await form.getByLabel("Name").fill(name);
    await form.getByLabel("Price (KES)").fill("1200");
    await form.getByLabel("Lasts").fill("2");
    await form.getByLabel("Unit").selectOption("week");
    await form.getByRole("button", { name: "Create plan" }).click();
    await expect(form).toBeHidden();

    const card = page.getByRole("region", { name });
    await expect(card).toContainText("1,200");

    // Changing the price asks first; cancelling keeps the old price.
    await card.getByRole("button", { name: "Edit" }).click();
    const edit = page.getByRole("dialog", { name: `Edit ${name}` });
    await edit.getByLabel("Price (KES)").fill("1500");
    await edit.getByRole("button", { name: "Save changes" }).click();
    const confirm = page.getByRole("dialog", { name: `Change ${name}'s price?` });
    await expect(confirm).toContainText("Nobody is on this plan yet");
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await expect(confirm).toBeHidden();
    await edit.getByRole("button", { name: "Cancel" }).click();
    await expect(card).toContainText("1,200");

    await card.getByRole("button", { name: "Edit" }).click();
    await edit.getByLabel("Price (KES)").fill("1500");
    await edit.getByRole("button", { name: "Save changes" }).click();
    await confirm.getByRole("button", { name: "Change price" }).click();
    await expect(edit).toBeHidden();
    await expect(card).toContainText("1,500");

    // Nobody is on it, so retiring needs no replacement; it still asks.
    await card.getByRole("button", { name: "Retire" }).click();
    await page
      .getByRole("dialog", { name: `Retire ${name}` })
      .getByRole("button", { name: "Continue" })
      .click();
    await page.getByRole("button", { name: "Retire plan" }).click();
    await expect(card).toContainText("Retired");
    await expect(card.getByRole("button", { name: "Reinstate" })).toBeVisible();
  });

  test("retiring a plan people are on asks where to move them", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/plans"));
    await page
      .getByRole("region", { name: "Standard" })
      .getByRole("button", { name: "Retire" })
      .click();
    const dialog = page.getByRole("dialog", { name: "Retire Standard" });
    await expect(dialog.getByLabel("Move them to")).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByRole("region", { name: "Standard" })).not.toContainText("Retired");
  });

  test("cancelling 'Put on plan' leaves the person without one", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("link", { name: /Brian Mwangi/ }).click();
    const panel = page.getByRole("region", { name: "Details for Brian Mwangi" });
    await expect(panel).toContainText("Not on a plan yet.");

    await panel.getByRole("button", { name: "Put on a plan" }).click();
    const form = page.getByRole("dialog", { name: "Put Brian on a plan" });
    const select = form.getByLabel("Plan");
    const dayPass = await select.locator("option", { hasText: "Day pass" }).getAttribute("value");
    await select.selectOption(dayPass ?? "");
    await form.getByRole("button", { name: "Continue" }).click();
    const confirm = page.getByRole("dialog", { name: "Put Brian on Day pass?" });
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await form.getByRole("button", { name: "Cancel" }).click();
    await expect(form).toBeHidden();
    await expect(panel).toContainText("Not on a plan yet.");
  });

  test("a member's details show their plan and paid-until date", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("link", { name: /Wanjiku Kamau/ }).click();
    const panel = page.getByRole("region", { name: "Details for Wanjiku Kamau" });
    await expect(panel).toContainText("Standard");
    await expect(panel).toContainText("Paid until");
  });
});

test.describe("the member home", () => {
  test.use({ storageState: SESSIONS.member });

  test("shows the plan, days left and next renewal price", async ({ page }) => {
    await page.goto(gym("ironworks", "/me"));
    const card = page.getByRole("region", { name: "Membership" });
    await expect(card).toContainText("Standard");
    await expect(card).toContainText(/\d+ days? left/);
    await expect(card).toContainText("costs KES 3,500");
  });
});

test("the public site lists the plans for sale @phone", async ({ page }) => {
  await page.goto(gym("ironworks"));
  const plans = page.locator("#plans");
  await expect(plans.getByRole("region", { name: "Standard" })).toContainText("3,500");
  await expect(plans.getByRole("region", { name: "Family of 4" })).toContainText(
    "Up to 4 people, one payment",
  );
  await expect(plans.getByRole("region", { name: "Student" })).toContainText("under 25");
});
