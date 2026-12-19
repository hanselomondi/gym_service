import { execFileSync } from "node:child_process";
import path from "node:path";

import { expect, type Page, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

/**
 * Onboarding end to end: an admin adds a new member, the member opens the link from their
 * SMS, sets a password, and signs in with their phone number.
 *
 * Locally nothing is really sent, so the SMS is read from the API container's outbox.
 * Override OUTBOX_CMD to read it some other way (it gets the phone number appended).
 */
const REPO = path.resolve(__dirname, "../..");
const OUTBOX_CMD = (
  process.env.OUTBOX_CMD ??
  "docker compose -f compose.deployed.yml exec -T api python manage.py outbox --last 1 --body-only --to"
).split(" ");

function latestLinkTo(phone: string): string {
  const body = execFileSync(OUTBOX_CMD[0], [...OUTBOX_CMD.slice(1), phone], {
    cwd: REPO,
    encoding: "utf8",
  });
  const match = body.match(/https?:\/\/\S+\/activate\/[\w-]+/);
  if (!match) throw new Error(`No set-password link in the last SMS to ${phone}:\n${body}`);
  return new URL(match[0]).pathname; // the test's baseURL decides the host
}

/** A fresh Safaricom-style number per run, so reruns never meet "already in this gym". */
function newPhone(): { local: string; username: string } {
  const digits = String(Date.now()).slice(-8);
  return { local: `07${digits}`, username: `2547${digits}` };
}

async function fillOnboardForm(page: Page, first: string, last: string, phone: string) {
  const form = page.getByRole("dialog", { name: "Onboard a person" });
  await form.getByLabel("First name").fill(first);
  await form.getByLabel("Last name").fill(last);
  await form.getByLabel("Phone number").fill(phone);
  await form.getByRole("button", { name: "Continue" }).click();
  return form;
}

test.describe("onboarding", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("cancelling the confirmation onboards nobody", async ({ page }) => {
    const phone = newPhone();
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("button", { name: "Onboard person" }).click();
    const form = await fillOnboardForm(page, "Never", "Added", phone.local);

    const confirm = page.getByRole("dialog", { name: "Onboard Never Added?" });
    await expect(confirm).toContainText(`by SMS to ${phone.local}`);
    await confirm.getByRole("button", { name: "Cancel" }).click();

    // Back on the form, with what was typed still there.
    await expect(confirm).toBeHidden();
    await expect(form.getByLabel("First name")).toHaveValue("Never");
    await form.getByRole("button", { name: "Cancel" }).click();
    await expect(form).toBeHidden();
    await expect(page.getByRole("link", { name: /Never Added/ })).toHaveCount(0);
  });

  test("the form says what's missing before asking anything", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("button", { name: "Onboard person" }).click();
    const form = page.getByRole("dialog", { name: "Onboard a person" });
    await form.getByRole("button", { name: "Continue" }).click();
    await expect(form).toContainText("Enter their first name.");
    await expect(form).toContainText("Add a phone number or an email.");
  });

  test("a new member sets a password from the SMS link and signs in", async ({ page, browser }) => {
    // Two browsers, two Keycloak sign-ins and the outbox: ~15 s alone, longer with every worker busy.
    test.slow();
    const phone = newPhone();
    const name = `Wanjiru E2e${phone.local.slice(-4)}`;

    // The admin onboards them.
    await page.goto(gym("ironworks", "/admin/people"));
    await page.getByRole("button", { name: "Onboard person" }).click();
    await fillOnboardForm(page, "Wanjiru", name.split(" ")[1], phone.local);
    await page
      .getByRole("dialog", { name: `Onboard ${name}?` })
      .getByRole("button", { name: "Onboard and send" })
      .click();

    const panel = page.getByRole("region", { name: `Details for ${name}` });
    await expect(panel).toBeVisible();
    await expect(panel.getByText("Invited", { exact: true })).toBeVisible();
    await expect(panel).toContainText(`SMS to +${phone.username}`);

    // The member, on their own phone. In the test runner new contexts inherit test.use's
    // storageState, so empty it explicitly: no admin session.
    const member = await browser.newContext({ storageState: { cookies: [], origins: [] } });
    const phonePage = await member.newPage();
    await phonePage.goto(latestLinkTo(phone.local));
    await expect(phonePage.getByRole("heading", { name: "Set your password" })).toBeVisible();
    await expect(phonePage.getByText(phone.username)).toBeVisible();

    await phonePage.getByLabel("New password").fill("short");
    await phonePage.getByLabel("Type it again").fill("short");
    await phonePage.getByRole("button", { name: "Set password" }).click();
    await expect(phonePage.locator("#password-error")).toHaveText("Use at least 10 characters.");

    await phonePage.getByLabel("New password").fill("e2e-good-password");
    await phonePage.getByLabel("Type it again").fill("e2e-good-password");
    await phonePage.getByRole("button", { name: "Set password" }).click();
    await expect(phonePage.getByText("You're all set")).toBeVisible();

    await phonePage.getByRole("link", { name: "Sign in" }).click();
    await phonePage.locator("#username").fill(phone.username);
    await phonePage.locator("#password").fill("e2e-good-password");
    await phonePage.locator("#kc-login").click();
    await expect(phonePage).toHaveURL(gym("ironworks", "/me"));

    // The link works once only.
    await phonePage.goto(latestLinkTo(phone.local));
    await expect(phonePage.getByRole("heading", { name: "This link has been used" })).toBeVisible();
    await member.close();

    // And the admin now sees them as active.
    await page.reload();
    await expect(panel.getByText("Active", { exact: true })).toBeVisible();
  });
});

test("an unknown set-password link says so @phone", async ({ page }) => {
  await page.goto("/activate/not-a-real-link");
  await expect(page.getByRole("heading", { name: "This link doesn't work" })).toBeVisible();
});
