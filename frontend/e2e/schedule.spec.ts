import { expect, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

/** "YYYY-MM-DD" in gym time, `days` from today. */
function gymDay(days: number): string {
  const date = new Date(Date.now() + days * 86_400_000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(date);
}

/** The Monday on or before `day`. */
function monday(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7));
  return date.toISOString().slice(0, 10);
}

test.describe("schedule", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("add a class, refuse a clash, then cancel it after confirming", async ({ page }) => {
    const name = `E2E Spin ${String(Date.now()).slice(-6)}`;
    const day = gymDay(9);
    await page.goto(gym("ironworks", "/admin/schedule"));
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Schedule");

    // A class type of its own, so nothing seeded is touched.
    await page.getByRole("button", { name: "New class type" }).click();
    const typeForm = page.getByRole("dialog", { name: "New class type" });
    await typeForm.getByLabel("Name").fill(name);
    await typeForm.getByLabel("Usual length (minutes)").fill("40");
    await typeForm.getByRole("button", { name: "Add class type" }).click();
    await expect(typeForm).toBeHidden();
    await expect(page.getByRole("listitem", { name })).toContainText("40 min");

    // Brian's evening shift ends at 21:00; a class at 21:30 is free.
    const add = async () => {
      await page.getByRole("button", { name: "+ Add class or shift" }).click();
      const form = page.getByRole("dialog", { name: "Add a class or shift" });
      await form.getByLabel("Class type").selectOption({ label: name });
      await form.getByLabel("Coach").selectOption({ label: "Brian Mwangi" });
      await form.getByLabel("Day", { exact: true }).fill(day);
      await form.getByLabel("Starts").fill("21:30");
      await expect(form.getByLabel("Minutes")).toHaveValue("40");
      await form.getByRole("button", { name: "Add to schedule" }).click();
      return form;
    };
    await expect(await add()).toBeHidden();

    // The same coach at the same time is refused, saying what it clashes with.
    const clash = await add();
    await expect(clash).toContainText(`Brian already has ${name}`);
    await clash.getByRole("button", { name: "Cancel" }).click();

    await page.goto(gym("ironworks", `/admin/schedule?week=${monday(day)}`));
    const block = page.getByRole("button", { name: `21:30 ${name} Brian` });
    await block.click();
    const panel = page.getByRole("dialog", { name });
    await expect(panel).toContainText("Just this once");

    await panel.getByRole("button", { name: "Cancel this one" }).click();
    const confirm = page.getByRole("dialog", { name: new RegExp(`Cancel ${name} on`) });
    await confirm.getByRole("button", { name: "Cancel", exact: true }).click();
    await expect(confirm).toBeHidden();
    await expect(panel).toContainText("Scheduled");

    await panel.getByRole("button", { name: "Cancel this one" }).click();
    await confirm.getByRole("button", { name: "Cancel this one" }).click();
    await expect(panel).toBeHidden();
    await expect(page.getByRole("button", { name: `21:30 ${name} Cancelled` })).toBeVisible();

    // Retire the class type again so the public Programs stay as seeded.
    const row = page.getByRole("listitem", { name });
    await row.getByRole("button", { name: "Retire" }).click();
    await page
      .getByRole("dialog", { name: `Retire ${name}?` })
      .getByRole("button", { name: "Retire" })
      .click();
    await expect(row).toContainText("Retired");
  });
});

test.describe("timetable", () => {
  test("the public site lists programs and this week's classes, never shifts", async ({ page }) => {
    await page.goto(gym("ironworks"));
    await expect(page.getByRole("heading", { name: "Coached classes" })).toBeVisible();
    await expect(page.locator("#programs")).toContainText("Strength");

    await page.getByRole("link", { name: "This week's classes" }).click();
    const tabs = page.getByRole("tablist", { name: "Day" });
    await expect(tabs.getByRole("tab")).toHaveCount(7);
    // Saturday has the seeded 08:00 HIIT.
    await tabs.getByRole("tab", { name: /^Sat/ }).click();
    await expect(page.getByRole("tabpanel")).toContainText("HIIT");
    await expect(page.getByRole("tabpanel")).toContainText("with Brian");
    await expect(page.locator("#timetable")).not.toContainText("Front desk");
  });

  test.describe("member", () => {
    test.use({ storageState: SESSIONS.member });

    test("sees the classes tab", async ({ page }) => {
      await page.goto(gym("ironworks", "/me"));
      await page.getByRole("link", { name: "Classes" }).click();
      await expect(page.getByRole("heading", { level: 1 })).toHaveText("Classes");
      await expect(page.getByText("No booking needed")).toBeVisible();
      await expect(page.getByRole("tablist", { name: "Day" })).toBeVisible();
    });
  });
});
