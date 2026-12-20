import { expect, test } from "@playwright/test";

import { gym, SESSIONS } from "./helpers";

const API = process.env.E2E_API_URL ?? "http://api.localhost";

/** The admin dashboard, on the seeded demo history (seed_dev). */
test.describe("dashboard", () => {
  test.use({ storageState: SESSIONS["ironworks-admin"] });

  test("shows the headline numbers, charts and what needs attention", async ({ page }) => {
    // A request waiting for an answer of its own: seeded ones close once their day passes.
    const digits = String(Date.now()).slice(-8);
    const asked = await page.request.post(`${API}/api/v1/public/gyms/ironworks/visit-requests/`, {
      data: {
        name: `Dashboard Visitor ${digits.slice(-4)}`,
        phone_number: `07${digits}`,
        preferred_day: new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Nairobi" }).format(
          new Date(),
        ),
        part_of_day: "evening",
      },
      headers: { "X-Visitor-IP": `e2e-dashboard-${digits}` },
    });
    expect(asked.status()).toBe(201);

    await page.goto(gym("ironworks", "/admin"));

    const numbers = page.getByRole("region", { name: "Headline numbers" });
    await expect(numbers).toContainText("All-time sign-ups");
    await expect(numbers).toContainText("Active memberships");
    await expect(numbers).toContainText(/Revenue · \w+/);
    await expect(numbers).toContainText("Expiring in 7 days");

    // Charts carry their numbers in a table for screen readers.
    const revenue = page.getByRole("region", { name: "Monthly revenue" });
    await expect(
      revenue.getByRole("table", { name: /Monthly revenue/ }).getByRole("row"),
    ).toHaveCount(13);
    await expect(page.getByRole("region", { name: "Active by plan" })).toContainText("Family");

    const signups = page.getByRole("region", { name: "New sign-ups" });
    await expect(signups.getByRole("table", { name: "New sign-ups by week" })).toBeAttached();
    await signups.getByRole("button", { name: "Month" }).click();
    await expect(signups.getByRole("button", { name: "Month" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await expect(signups.getByRole("table", { name: "New sign-ups by month" })).toBeAttached();

    const attention = page.getByRole("region", { name: "Needs attention" });
    await expect(attention).toContainText(/visit requests? waiting/);
    await expect(attention.getByRole("link", { name: "Visit requests →" }).first()).toBeVisible();
  });

  test("Onboard person opens the onboarding form", async ({ page }) => {
    await page.goto(gym("ironworks", "/admin"));
    await page.getByRole("link", { name: "+ Onboard person" }).click();

    const dialog = page.getByRole("dialog", { name: "Onboard a person" });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Cancel" }).click();
    await expect(dialog).toBeHidden();
    await expect(page).toHaveURL(/\/admin\/people$/);
  });
});
