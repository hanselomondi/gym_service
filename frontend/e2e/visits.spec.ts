import { execFileSync } from "node:child_process";
import path from "node:path";

import { type APIRequestContext, expect, type Page, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

/**
 * Visit requests end to end: a visitor asks on the public site, an admin confirms a time
 * (which texts the visitor) or declines, then records the visit.
 */
const API = process.env.E2E_API_URL ?? "http://api.localhost";
const REPO = path.resolve(__dirname, "../..");
const OUTBOX_CMD = (
  process.env.OUTBOX_CMD ??
  "docker compose -f compose.deployed.yml exec -T api python manage.py outbox --last 1 --body-only --to"
).split(" ");

function lastSmsTo(phone: string): string {
  return execFileSync(OUTBOX_CMD[0], [...OUTBOX_CMD.slice(1), phone], {
    cwd: REPO,
    encoding: "utf8",
  });
}

/** A fresh number and name per run, so reruns never meet an earlier open request. */
function newVisitor(name: string) {
  const digits = String(Date.now()).slice(-8);
  return { name: `${name} ${digits.slice(-4)}`, local: `07${digits}`, e164: `+2547${digits}` };
}

const nairobiToday = () =>
  new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(new Date());

/** Ask for a visit straight through the public API (the form has its own test). */
async function askToVisit(request: APIRequestContext, visitor: { name: string; local: string }) {
  const res = await request.post(`${API}/api/v1/public/gyms/ironworks/visit-requests/`, {
    data: {
      name: visitor.name,
      phone_number: visitor.local,
      preferred_day: nairobiToday(),
      part_of_day: "evening",
    },
    // Its own rate-limit bucket, so reruns never hit the per-visitor limit.
    headers: { "X-Visitor-IP": `e2e-${visitor.local}` },
  });
  expect(res.status()).toBe(201);
}

async function openTab(page: Page, tab: "New" | "Booked" | "Visited" | "Closed") {
  await page
    .getByRole("navigation", { name: "Visit requests by state" })
    .getByRole("link", { name: new RegExp(`^${tab}`) })
    .click();
  await expect(page).toHaveURL(new RegExp(`tab=${tab.toLowerCase()}`));
}

test("a visitor asks for a visit, checking the details first", async ({ page }) => {
  const visitor = newVisitor("Esther Visitor");
  await page.goto(gym("ironworks", "/#visit"));
  const form = page.locator("#visit");

  await form.getByRole("button", { name: "Request visit" }).click();
  await expect(form.getByText("Tell us your name.")).toBeVisible();

  await form.getByLabel("Your name").fill(visitor.name);
  await form.getByLabel("Phone number").fill(visitor.local);
  await form.getByLabel("Time").selectOption("morning");
  await form.getByRole("button", { name: "Request visit" }).click();

  // Cancelling the review sends nothing and keeps what was typed.
  const review = page.getByRole("dialog", { name: "Your visit" });
  await expect(review).toContainText(visitor.name);
  await expect(review).toContainText("Today");
  await review.getByRole("button", { name: "Cancel" }).click();
  await expect(review).toBeHidden();
  await expect(form.getByLabel("Your name")).toHaveValue(visitor.name);

  await form.getByRole("button", { name: "Request visit" }).click();
  await review.getByRole("button", { name: "Confirm request" }).click();

  const done = page.getByRole("status");
  await expect(done.getByRole("heading", { name: "Visit requested." })).toBeVisible();
  await expect(done).toContainText(`Thanks, Esther. We'll text 0${visitor.local.slice(1, 4)}`);
  await done.getByRole("button", { name: "Back to home page" }).click();
  await expect(form.getByLabel("Your name")).toHaveValue("");
});

test.describe("the admin answers visit requests", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("confirm after cancelling once, then record the visit", async ({ page }) => {
    const visitor = newVisitor("Peter Confirm");
    await askToVisit(page.request, visitor);
    await page.goto(gym("ironworks", "/admin/visits"));
    await expect(page.getByRole("link", { name: /^Visit requests \d+ waiting/ })).toBeVisible();

    const card = page.getByRole("article", { name: visitor.name });
    await expect(card).toContainText("asked for");
    await card.getByLabel("Day").fill(nextDay());
    await card.getByLabel("Time").fill("18:30");

    const dialog = page.getByRole("dialog", { name: "Confirm this visit?" });
    await card.getByRole("button", { name: "Confirm and send SMS" }).click();
    await expect(dialog).toContainText(`We will text ${visitor.name}`);
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeHidden();
    await expect(card.getByText("New", { exact: true })).toBeVisible();

    await card.getByRole("button", { name: "Confirm and send SMS" }).click();
    await dialog.getByRole("button", { name: "Confirm and send SMS" }).click();
    await expect(card).toBeHidden(); // it leaves the New tab
    expect(lastSmsTo(visitor.e164)).toMatch(/your visit is booked for \w{3} \d+ \w{3}, 18:30/);

    await openTab(page, "Booked");
    const booked = page.getByRole("article", { name: visitor.name });
    await expect(booked).toContainText("Confirmed for");
    await expect(booked.getByRole("button", { name: "No-show" })).toHaveCount(0); // not before the time
    await booked.getByRole("button", { name: "They visited" }).click();
    await page
      .getByRole("dialog", { name: "Mark as visited?" })
      .getByRole("button", { name: "Mark as visited" })
      .click();
    await expect(booked).toBeHidden();

    // They liked it: onboarding opens filled in from the request and marks it Joined.
    await openTab(page, "Visited");
    await page
      .getByRole("article", { name: visitor.name })
      .getByRole("link", { name: "Onboard as member" })
      .click();
    const form = page.getByRole("dialog", { name: `Onboard ${visitor.name} as a member` });
    await expect(form.getByLabel("First name")).toHaveValue("Peter");
    await expect(form.getByLabel("Last name")).toHaveValue(
      visitor.name.split(" ").slice(1).join(" "),
    );
    await expect(form.getByLabel("Phone number")).toHaveValue(visitor.e164);
    await form.getByRole("button", { name: "Continue" }).click();
    const confirmOnboard = page.getByRole("dialog", { name: `Onboard ${visitor.name}?` });
    await expect(confirmOnboard).toContainText("Their visit request moves to Joined");
    await confirmOnboard.getByRole("button", { name: "Onboard and send" }).click();
    await expect(page.getByRole("region", { name: `Details for ${visitor.name}` })).toBeVisible();

    await page.goto(gym("ironworks", "/admin/visits?tab=closed"));
    const joined = page.getByRole("article", { name: visitor.name });
    await expect(joined.getByText("Joined", { exact: true })).toBeVisible();
    await expect(joined).toContainText("Became a member");
  });

  test("declining texts the visitor and closes the request", async ({ page }) => {
    const visitor = newVisitor("Ruth Decline");
    await askToVisit(page.request, visitor);
    await page.goto(gym("ironworks", "/admin/visits"));

    const card = page.getByRole("article", { name: visitor.name });
    await card.getByRole("button", { name: "Decline" }).click();
    await page
      .getByRole("dialog", { name: "Decline this request?" })
      .getByRole("button", { name: "Decline and send SMS" })
      .click();
    await expect(card).toBeHidden();
    expect(lastSmsTo(visitor.e164)).toContain("sorry, we can't book your visit on");

    await openTab(page, "Closed");
    await expect(page.getByRole("article", { name: visitor.name })).toContainText("Declined");
  });
});

function nextDay(): string {
  const [y, m, d] = nairobiToday().split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + 1)).toISOString().slice(0, 10);
}
