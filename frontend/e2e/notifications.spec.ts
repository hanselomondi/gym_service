import { type Browser, expect, type Page, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

async function signedInAs(browser: Browser, who: keyof typeof SESSIONS): Promise<Page> {
  const context = await browser.newContext({ storageState: SESSIONS[who] });
  return context.newPage();
}

/** "YYYY-MM-DD" in gym time, `days` from today. */
function gymDay(days: number): string {
  const date = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(date);
}

async function write(page: Page, title: string, body: string) {
  await page.goto(gym("ironworks", "/admin/notifications"));
  await page.getByRole("radio", { name: "Active members" }).check();
  await page.getByLabel("Title").fill(title);
  await page.getByLabel("Message").fill(body);
  // The count comes from the API once the form settles.
  await expect(page.getByText(/Goes to \d+ (person|people)/)).toBeVisible();
}

test("an admin sends a message after confirming, and the member reads it in the inbox", async ({
  browser,
}) => {
  const title = `E2E news ${String(Date.now()).slice(-6)}`;
  const admin = await signedInAs(browser, "ironworks-admin");
  await write(admin, title, "The sauna is open again from Monday.");
  await expect(admin.getByRole("complementary", { name: "Phone preview" })).toContainText(title);

  // Cancelling the confirmation sends nothing.
  await admin.getByRole("button", { name: "Send now" }).click();
  const ask = admin.getByRole("dialog", { name: "Send this now?" });
  await expect(ask).toContainText("A sent message can't be taken back.");
  await ask.getByRole("button", { name: "Cancel" }).click();
  await expect(admin.getByRole("status").filter({ hasText: "Sent to" })).toHaveCount(0);

  await admin.getByRole("button", { name: "Send now" }).click();
  await admin
    .getByRole("dialog", { name: "Send this now?" })
    .getByRole("button", { name: "Send now" })
    .click();
  await expect(admin.getByRole("status").filter({ hasText: /Sent to \d+/ })).toBeVisible();
  const sent = admin.locator("section", { has: admin.getByRole("heading", { name: "Sent" }) });
  await expect(sent).toContainText(title);

  const member = await signedInAs(browser, "member");
  await member.goto(gym("ironworks", "/me"));
  await expect(member.getByRole("region", { name: "Latest" })).toContainText(title);
  await expect(member.getByRole("link", { name: /^Inbox\s*\d+\s*unread$/ })).toBeVisible();

  await member.goto(gym("ironworks", "/me/inbox?show=unread"));
  const item = member.getByRole("button", { name: new RegExp(`${title}.*\\(unread\\)`) });
  await item.click();
  await expect(
    member.getByRole("button", { name: new RegExp(`${title}.*\\(unread\\)`) }),
  ).toHaveCount(0);

  await member.goto(gym("ironworks", "/me/inbox"));
  await expect(member.getByRole("button", { name: new RegExp(title) })).toBeVisible();
});

test("a scheduled message waits, and cancelling it needs a confirmation", async ({ browser }) => {
  const title = `E2E later ${String(Date.now()).slice(-6)}`;
  const admin = await signedInAs(browser, "ironworks-admin");
  await write(admin, title, "Bring a towel tomorrow.");
  await admin.getByRole("radio", { name: "Schedule for later" }).check();
  await admin.getByLabel("Send on").fill(`${gymDay(2)}T09:00`);
  await admin.getByRole("button", { name: "Schedule" }).click();
  const ask = admin.getByRole("dialog", { name: "Schedule this message?" });
  await expect(ask).toContainText("You can cancel it until then.");
  await ask.getByRole("button", { name: "Schedule" }).click();
  await expect(admin.getByRole("status").filter({ hasText: "Scheduled for" })).toBeVisible();

  const scheduled = admin.locator("section", {
    has: admin.getByRole("heading", { name: "Scheduled" }),
  });
  const row = scheduled
    .locator("div")
    .filter({ hasText: title })
    .filter({ has: admin.getByRole("button", { name: "Cancel" }) })
    .last();
  await expect(row).toContainText("Goes ");

  // Keeping it changes nothing.
  await row.getByRole("button", { name: "Cancel" }).click();
  await admin
    .getByRole("dialog", { name: `Cancel "${title}"?` })
    .getByRole("button", { name: "Keep it" })
    .click();
  await expect(scheduled).toContainText(title);

  await row.getByRole("button", { name: "Cancel" }).click();
  await admin
    .getByRole("dialog", { name: `Cancel "${title}"?` })
    .getByRole("button", { name: "Cancel message" })
    .click();
  const sent = admin.locator("section", { has: admin.getByRole("heading", { name: "Sent" }) });
  await expect(sent.locator("div", { hasText: title }).last()).toContainText("Cancelled");
});

test("an event audience needs an event picked first", async ({ browser }) => {
  const admin = await signedInAs(browser, "ironworks-admin");
  await admin.goto(gym("ironworks", "/admin/notifications"));
  await admin.getByRole("radio", { name: "Going to an event" }).check();
  await admin.getByLabel("Title").fill("Meet at 6");
  await admin.getByLabel("Message").fill("We leave the gym at 6 sharp.");
  await admin.getByRole("button", { name: "Send now" }).click();
  await expect(admin.getByText("Pick the event.")).toBeVisible();
  await expect(admin.getByRole("dialog")).toHaveCount(0);
});

test("a member turns gym news by SMS off and on, and it stays", async ({ browser }) => {
  const member = await signedInAs(browser, "member");
  await member.goto(gym("ironworks", "/me/inbox"));
  const sms = member.getByRole("checkbox", { name: /Gym news by SMS/ });
  await expect(sms).toBeChecked();
  await sms.uncheck();
  await expect(sms).toBeEnabled();
  await member.reload();
  await expect(member.getByRole("checkbox", { name: /Gym news by SMS/ })).not.toBeChecked();
  await member.getByRole("checkbox", { name: /Gym news by SMS/ }).check();
  await expect(member.getByRole("checkbox", { name: /Gym news by SMS/ })).toBeEnabled();
  await member.reload();
  await expect(member.getByRole("checkbox", { name: /Gym news by SMS/ })).toBeChecked();
});

test("/inbox takes each person to their own inbox", async ({ browser }) => {
  const member = await signedInAs(browser, "member");
  await member.goto(gym("ironworks", "/inbox"));
  await expect(member).toHaveURL(/\/me\/inbox$/);

  const desk = await signedInAs(browser, "ironworks-desk");
  await desk.goto(gym("ironworks", "/inbox"));
  await expect(desk).toHaveURL(/\/staff\/inbox$/);
  await expect(desk.getByRole("heading", { level: 1, name: "Inbox" })).toBeVisible();
  await expect(desk.getByRole("link", { name: /^Inbox/ })).toHaveAttribute("aria-current", "page");
});

test("the app can be added to the home screen", async ({ request }) => {
  const manifest = await request.get(gym("ironworks", "/manifest.webmanifest"));
  expect(manifest.ok()).toBe(true);
  expect((await manifest.json()).display).toBe("standalone");
  const worker = await request.get(gym("ironworks", "/sw.js"));
  expect(worker.headers()["cache-control"]).toContain("no-cache");
  expect(await worker.text()).toContain("notificationclick");
});
