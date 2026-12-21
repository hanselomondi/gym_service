import { type Browser, expect, type Page, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

/** "YYYY-MM-DD" in gym time, `days` from today. */
function gymDay(days: number): string {
  const date = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(date);
}

async function signedInAs(browser: Browser, who: keyof typeof SESSIONS): Promise<Page> {
  const context = await browser.newContext({ storageState: SESSIONS[who] });
  return context.newPage();
}

/** As the admin: add an event `days` ahead and publish it. Returns the event's page. */
async function publishEvent(page: Page, title: string, { price = 0, days = 10 } = {}) {
  await page.goto(gym("ironworks", "/admin/events"));
  await page.getByRole("button", { name: "New event" }).click();
  const form = page.getByRole("dialog", { name: "New event" });
  await form.getByLabel("Name").fill(title);
  await form.getByLabel("Starts").fill(`${gymDay(days)}T09:00`);
  await form.getByLabel("Ends").fill(`${gymDay(days)}T11:00`);
  await form.getByLabel("Price (KES)").fill(String(price));
  await form.getByRole("button", { name: "Save draft" }).click();

  await expect(page).toHaveURL(/\/admin\/events\/[0-9a-f-]{36}$/);
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toHaveText(title);
  await expect(heading.locator("xpath=..")).toContainText("Draft");
  await page.getByRole("button", { name: "Publish" }).click();
  const confirm = page.getByRole("dialog", { name: `Publish ${title}?` });
  await confirm.getByRole("button", { name: "Publish" }).click();

  const share = page.getByRole("status").filter({ hasText: "Tell the gym's WhatsApp group?" });
  await expect(share.getByRole("link", { name: "Share to WhatsApp" })).toHaveAttribute(
    "href",
    new RegExp(`^https://wa\\.me/\\?text=.*${encodeURIComponent(title)}`),
  );
}

test("a member takes a spot at a free event and gives it up after confirming", async ({
  browser,
}) => {
  const title = `E2E Run ${String(Date.now()).slice(-6)}`;
  const admin = await signedInAs(browser, "ironworks-admin");
  await publishEvent(admin, title);

  const member = await signedInAs(browser, "member");
  await member.goto(gym("ironworks", "/me/events"));
  const card = member.getByRole("article", { name: title });
  await card.getByRole("button", { name: "I'm going" }).click();
  const going = card.getByRole("button", { name: /You're going/ });
  await expect(going).toBeVisible();

  // Cancelling the confirmation keeps the spot.
  await going.click();
  const ask = member.getByRole("dialog", { name: `Give up your spot at ${title}?` });
  await ask.getByRole("button", { name: "Cancel" }).click();
  await expect(going).toBeVisible();

  await going.click();
  await ask.getByRole("button", { name: "Give up my spot" }).click();
  await expect(card.getByRole("button", { name: "I'm going" })).toBeVisible();

  // The admin sees nobody holding a spot.
  await admin.reload();
  await expect(admin.getByRole("region", { name: "Who's going" })).toContainText("Cancelled");
});

test.describe("as the admin", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("cancelling a paid event owes refunds, which are marked sent", async ({ page }) => {
    const title = `E2E Hike ${String(Date.now()).slice(-6)}`;
    await publishEvent(page, title, { price: 500, days: 11 });

    // Cash at the desk for Wanjiku.
    await page.getByRole("button", { name: "Give someone a spot" }).click();
    const give = page.getByRole("dialog", { name: `A spot at ${title}` });
    await give.getByLabel("Member").selectOption({ label: "Wanjiku Kamau" });
    await give.getByRole("button", { name: "Give the spot" }).click();
    await page
      .getByRole("dialog", { name: "Received KES 500 in cash?" })
      .getByRole("button", { name: "Yes, received KES 500" })
      .click();
    const who = page.getByRole("region", { name: "Who's going" });
    await expect(who).toContainText("Wanjiku Kamau");
    await expect(who).toContainText("KES 500, Cash");

    // Cancel the event: a reason, then a red confirmation that says what happens.
    await page.getByRole("button", { name: "Cancel event" }).click();
    const cancel = page.getByRole("dialog", { name: `Cancel ${title}` });
    await cancel.getByRole("button", { name: "Continue" }).click();
    await expect(cancel).toContainText("Say why");
    await cancel.getByLabel("Reason").fill("Heavy rain is forecast");
    await cancel.getByRole("button", { name: "Continue" }).click();
    const sure = page.getByRole("dialog", { name: `Cancel ${title}?` });
    await expect(sure).toContainText("1 paid spot becomes a refund");
    await sure.getByRole("button", { name: "Cancel the event" }).click();
    await expect(page.getByText("Cancelled", { exact: true }).first()).toBeVisible();
    await expect(
      page.getByRole("status").filter({ hasText: "Tell the gym's WhatsApp group?" }),
    ).toBeVisible();

    // It's listed under Refunds to send until marked sent.
    await page.goto(gym("ironworks", "/admin/events"));
    const refunds = page.getByRole("region", { name: "Refunds to send" });
    const row = refunds.getByRole("listitem").filter({ hasText: title });
    await expect(row).toContainText("Wanjiku Kamau");
    await expect(row).toContainText("KES 500");
    await row.getByRole("link", { name: "Open" }).click();

    await page.getByRole("button", { name: "Mark refunded" }).click();
    const refund = page.getByRole("dialog", { name: "Refund Wanjiku Kamau" });
    await refund.getByLabel("How it was sent").fill("M-Pesa SLK4H7XY99");
    await refund.getByRole("button", { name: "Mark refunded" }).click();
    await expect(page.getByRole("region", { name: "Who's going" })).toContainText(
      "refunded: M-Pesa SLK4H7XY99",
    );

    await page.goto(gym("ironworks", "/admin/events"));
    await expect(
      page
        .getByRole("region", { name: "Refunds to send" })
        .getByRole("listitem")
        .filter({ hasText: title }),
    ).toHaveCount(0);
  });
});
