import { type Browser, expect, type Page, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

async function signedInAs(browser: Browser, who: keyof typeof SESSIONS): Promise<Page> {
  const context = await browser.newContext({ storageState: SESSIONS[who] });
  return context.newPage();
}

function unique(name: string): string {
  return `${name} ${String(Date.now()).slice(-6)}`;
}

function row(page: Page, name: string) {
  return page.getByRole("row").filter({ hasText: name });
}

test("the desk reports a fault and an admin records the repair's cost", async ({ browser }) => {
  const name = unique("E2E Rower");
  const admin = await signedInAs(browser, "ironworks-admin");
  await admin.goto(gym("ironworks", "/admin/inventory"));
  await admin.getByRole("button", { name: "Add equipment" }).click();
  const add = admin.getByRole("dialog", { name: "Add equipment" });
  await add.getByLabel("Name").fill(name);
  await add.getByLabel("Area").selectOption("cardio");
  await add.getByRole("button", { name: "Add equipment" }).click();
  await expect(row(admin, name)).toContainText("In service");

  const desk = await signedInAs(browser, "ironworks-desk");
  await desk.goto(gym("ironworks", "/staff/inventory"));
  await expect(row(desk, name).getByRole("button", { name: "Edit" })).toHaveCount(0);
  await row(desk, name).getByRole("button", { name: "Report a problem" }).click();
  const report = desk.getByRole("dialog", { name: `Take ${name} out of service?` });
  await report.getByRole("button", { name: "Take out of service" }).click();
  await expect(report.getByText("Say what's wrong.")).toBeVisible();
  await report.getByLabel("What's wrong?").fill("Seat rail sticks");
  await report.getByRole("button", { name: "Take out of service" }).click();
  await expect(row(desk, name)).toContainText("Under maintenance");
  await expect(row(desk, name)).toContainText("Seat rail sticks");
  await expect(row(desk, name).getByRole("button", { name: "Back in service" })).toHaveCount(0);

  await admin.reload();
  await row(admin, name).getByRole("button", { name: "Back in service" }).click();
  const back = admin.getByRole("dialog", { name: `Put ${name} back in service?` });
  await back.getByLabel("Repair cost, KES (optional)").fill("2500");
  await back.getByLabel("Paid with").selectOption("cash");
  await back.getByRole("button", { name: "Back in service" }).click();
  await expect(row(admin, name)).toContainText("In service");
  await expect(admin.getByText("Repairs this month")).toBeVisible();
});

test("retiring equipment needs a confirmation, and cancelling keeps it", async ({ browser }) => {
  const name = unique("E2E Bench");
  const admin = await signedInAs(browser, "ironworks-admin");
  await admin.goto(gym("ironworks", "/admin/inventory"));
  await admin.getByRole("button", { name: "Add equipment" }).click();
  const add = admin.getByRole("dialog", { name: "Add equipment" });
  await add.getByLabel("Name").fill(name);
  await add.getByRole("button", { name: "Add equipment" }).click();

  await row(admin, name).getByRole("button", { name: "Retire" }).click();
  const ask = admin.getByRole("dialog", { name: `Retire ${name}?` });
  await ask.getByRole("button", { name: "Cancel" }).click();
  await expect(row(admin, name)).toContainText("In service");

  await row(admin, name).getByRole("button", { name: "Retire" }).click();
  await admin
    .getByRole("dialog", { name: `Retire ${name}?` })
    .getByRole("button", { name: "Retire for good" })
    .click();
  await expect(row(admin, name)).toContainText("Retired");
  await expect(row(admin, name).getByRole("button")).toHaveCount(0);
});

test("stock is added by an admin and counted by the desk", async ({ browser }) => {
  const name = unique("E2E Chalk");
  const admin = await signedInAs(browser, "ironworks-admin");
  await admin.goto(gym("ironworks", "/admin/inventory?tab=stock"));
  await admin.getByRole("button", { name: "Add stock item" }).click();
  const add = admin.getByRole("dialog", { name: "Add stock item" });
  await add.getByLabel("Name").fill(name);
  await add.getByLabel("Counted in").fill("blocks");
  await add.getByLabel("On hand now").fill("3");
  await add.getByLabel("Reorder below").fill("5");
  await add.getByRole("button", { name: "Add item" }).click();
  await expect(row(admin, name)).toContainText("Reorder");

  const desk = await signedInAs(browser, "ironworks-desk");
  await desk.goto(gym("ironworks", "/staff/inventory?tab=stock"));
  await row(desk, name).getByRole("button", { name: "+ Received" }).click();
  const received = desk.getByRole("dialog", { name: `${name} received` });
  await expect(received.getByLabel(/What it cost/)).toHaveCount(0);
  await received.getByLabel("How many blocks?").fill("10");
  await received.getByRole("button", { name: "Record" }).click();
  await expect(row(desk, name)).toContainText("13 blocks on hand");
  await expect(row(desk, name)).not.toContainText("Reorder");

  await row(desk, name).getByRole("button", { name: "− Used" }).click();
  const used = desk.getByRole("dialog", { name: `${name} used` });
  await used.getByLabel("How many blocks?").fill("20");
  await used.getByRole("button", { name: "Record" }).click();
  await expect(used.getByText("Not enough in stock")).toBeVisible();
  await used.getByRole("button", { name: "Cancel" }).click();

  await row(desk, name).getByRole("button", { name: "Count" }).click();
  const count = desk.getByRole("dialog", { name: `Count ${name}` });
  await count.getByLabel("How many blocks are there?").fill("12");
  await count.getByRole("button", { name: "Save count" }).click();
  await expect(row(desk, name)).toContainText("12 blocks on hand");

  await row(desk, name).getByRole("button", { name: "History" }).click();
  const history = desk.getByRole("dialog", { name: `${name}: history` });
  await expect(history).toContainText("Counted: 12 (was 13)");
  await expect(history).toContainText("Received 10");
});

test("the dashboard points at equipment being fixed", async ({ browser }) => {
  const admin = await signedInAs(browser, "ironworks-admin");
  await admin.goto(gym("ironworks", "/admin"));
  await expect(admin.getByText(/of equipment out of service/)).toBeVisible();
  await admin.getByRole("link", { name: "Inventory" }).last().click();
  await expect(admin).toHaveURL(/\/admin\/inventory$/);
  await expect(row(admin, "Treadmill 03")).toContainText("Under maintenance");
});
