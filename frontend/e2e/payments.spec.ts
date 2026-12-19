import { expect, type Page, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

/**
 * Payments end to end, on the `seed_dev` data with the fake M-Pesa gateway: prompts are
 * approved about 4 seconds after they're sent, and numbers ending in 000 decline.
 *
 * These share Wanjiku Kamau's membership (and only the latest payment can be voided), so
 * they run one after another.
 */
test.describe.configure({ mode: "serial" });

async function choosePeriods(page: Page, dialogName: string, label: string) {
  const dialog = page.getByRole("dialog", { name: dialogName });
  await dialog.getByLabel("How long").selectOption({ label });
  return dialog;
}

test.describe("the member pays with M-Pesa", () => {
  test.use({ storageState: SESSIONS.member });

  test("a declined prompt says why and offers to try again; cancelling sends nothing", async ({
    page,
  }) => {
    await page.goto(gym("ironworks", "/me"));
    await page
      .getByRole("region", { name: "Membership" })
      .getByRole("button", { name: "Pay with M-Pesa" })
      .click();
    const dialog = page.getByRole("dialog", { name: "Pay with M-Pesa" });
    await expect(dialog).toContainText("KES 3,500");
    await dialog.getByLabel("M-Pesa phone number").fill("0712 345 000");
    await dialog.getByRole("button", { name: "Continue" }).click();

    const confirm = page.getByRole("dialog", { name: "Send a KES 3,500 M-Pesa request?" });
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await expect(confirm).toBeHidden();
    await expect(dialog).toBeVisible(); // still on the form, nothing sent

    await dialog.getByRole("button", { name: "Continue" }).click();
    await confirm.getByRole("button", { name: "Send request" }).click();
    await expect(page.getByRole("dialog", { name: "Check your phone" })).toBeVisible();
    const failed = page.getByRole("dialog", { name: "Not paid" });
    await expect(failed).toContainText("cancelled on the phone", { timeout: 20_000 });
    await expect(failed.getByRole("button", { name: "Try again" })).toBeVisible();
  });

  test("paying for three months adds them and shows in payments", async ({ page }) => {
    await page.goto(gym("ironworks", "/me"));
    await page
      .getByRole("region", { name: "Membership" })
      .getByRole("button", { name: "Pay with M-Pesa" })
      .click();
    const dialog = await choosePeriods(page, "Pay with M-Pesa", "3 months");
    await expect(dialog).toContainText("KES 10,500");
    await dialog.getByLabel("M-Pesa phone number").fill("0712 345 678");
    await dialog.getByRole("button", { name: "Continue" }).click();
    await page
      .getByRole("dialog", { name: "Send a KES 10,500 M-Pesa request?" })
      .getByRole("button", { name: "Send request" })
      .click();

    const paid = page.getByRole("dialog", { name: "Paid" });
    await expect(paid).toContainText("KES 10,500 received", { timeout: 20_000 });
    const reference = (await paid.textContent())?.match(/Receipt (P[0-9A-Z]{7})/)?.[1];
    expect(reference).toBeTruthy();
    await paid.getByRole("button", { name: "Done" }).click();

    const history = page.getByRole("region", { name: "Payments" });
    await expect(history).toContainText(reference!);
    await expect(history).toContainText("KES 10,500");
  });
});

test.describe("the front desk takes cash", () => {
  test.use({ storageState: SESSIONS["ironworks-desk"] });

  test("finding a member and cancelling the cash confirmation records nothing", async ({
    page,
  }) => {
    await page.goto(gym("ironworks", "/staff/desk"));
    await page.getByLabel("Name or phone number").fill("Kamau");
    await page.getByRole("button", { name: "Find" }).click();
    const card = page.getByRole("region", { name: "Wanjiku Kamau" });
    await expect(card).toBeVisible();
    const takenBefore = await page.getByText(/^Taken today:/).textContent();

    await card.getByRole("button", { name: "Record cash" }).click();
    const dialog = page.getByRole("dialog", { name: "Record a cash payment" });
    await expect(dialog).toContainText("KES 3,500");
    await dialog.getByRole("button", { name: "Continue" }).click();
    const confirm = page.getByRole("dialog", { name: "Received KES 3,500 in cash?" });
    await expect(confirm).toContainText("Only confirm once you've counted it");
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByText(/^Taken today:/)).toHaveText(takenBefore!);
  });
});

test.describe("the admin", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("records cash, then voids it after confirming", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("link", { name: /Wanjiku Kamau/ }).click();
    const panel = page.getByRole("region", { name: "Details for Wanjiku Kamau" });
    const payments = panel.getByRole("region", { name: "Payments" });
    const paidUntil = await panel
      .getByText(/days left/)
      .first()
      .textContent();

    await payments.getByRole("button", { name: "Record cash" }).click();
    const dialog = page.getByRole("dialog", { name: "Record a cash payment" });
    await expect(dialog).toContainText("KES 3,500");
    await dialog.getByRole("button", { name: "Continue" }).click();
    await page.getByRole("button", { name: "Yes, received KES 3,500" }).click();
    await expect(dialog).toBeHidden();
    await expect(panel.getByText(/days left/).first()).not.toHaveText(paidUntil!);

    // The newest payment is the cash one; only it can be voided.
    const latest = payments.getByRole("listitem").first();
    await expect(latest).toContainText("Cash");
    await latest.getByRole("button", { name: "Void" }).click();
    const reason = page.getByRole("dialog", { name: /^Void P/ });
    await reason.getByRole("button", { name: "Continue" }).click();
    await expect(reason).toContainText("Say why");
    await reason.getByLabel("Why (kept in the log)").fill("e2e: recorded to test voiding");
    await reason.getByRole("button", { name: "Continue" }).click();

    const confirm = page.getByRole("dialog", { name: /^Void payment P/ });
    await expect(confirm).toContainText("This can't be undone");
    await confirm.getByRole("button", { name: "Cancel" }).click();
    await reason.getByRole("button", { name: "Cancel" }).click();
    await expect(latest).toContainText("Paid");

    await latest.getByRole("button", { name: "Void" }).click();
    await reason.getByLabel("Why (kept in the log)").fill("e2e: recorded to test voiding");
    await reason.getByRole("button", { name: "Continue" }).click();
    await confirm.getByRole("button", { name: "Void payment" }).click();
    await expect(latest).toContainText("Voided");
    await expect(panel.getByText(/days left/).first()).toHaveText(paidUntil!);
  });

  test("the payments page shows today's money and every payment", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/payments"));
    await expect(page.getByRole("region", { name: "Today" })).toContainText("Taken today");
    await expect(page.getByRole("table")).toContainText("Wanjiku Kamau");
    await page.getByRole("link", { name: "Voided" }).click();
    await expect(page.getByRole("table")).toContainText("Voided");
  });
});
