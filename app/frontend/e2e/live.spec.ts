import { expect, test } from "@playwright/test";

// End-to-end against a real backend through the Vite proxy (no API mocks).
// Needs an empty backend reachable at BACKEND_URL; run with LIVE=1.
test.skip(!process.env.LIVE, "set LIVE=1 and BACKEND_URL to run against a real backend");
test.describe.configure({ mode: "serial" });

test("a purchase flows from the dialog to the portfolio, holding and data pages", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "No holdings yet" })).toBeVisible();

  await page.getByRole("button", { name: "Add your first purchase" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a purchase" });
  // Symbol search needs an MCP provider; without one the dialog says so and manual entry still works.
  await dialog.getByRole("combobox").fill("LIVE");
  await expect(dialog.locator(".search-hint")).toBeVisible();
  await dialog.getByLabel("Purchase date").fill("2026-11-02");
  await dialog.getByLabel("Price per share").fill("20");
  await dialog.getByLabel("Shares").fill("4");
  await dialog.getByRole("button", { name: "Add purchase" }).click();
  await expect(dialog).toBeHidden();

  const holdings = page.getByRole("region", { name: "Holdings" });
  await expect(holdings.getByRole("rowheader", { name: /LIVE/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "No prices collected yet" })).toBeVisible();

  await holdings.getByRole("link", { name: /LIVE/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "LIVE" })).toBeVisible();
  await expect(page.getByText(/Not enough collected prices for a chart yet/)).toBeVisible();
  await expect(page.getByRole("region", { name: "Purchases" }).getByRole("row")).toHaveCount(2);

  await page.getByRole("link", { name: "News", exact: true }).click();
  await expect(page.getByText(/No holding reports were collected for this day/)).toBeVisible();

  // The browser's real Origin passes the backend's same-origin check through the proxy:
  // the run is accepted (202) and reaches a final state.
  await page.getByRole("link", { name: "Data", exact: true }).click();
  const job = page.getByRole("region", { name: "Stock update" });
  const started = page.waitForResponse((response) => response.url().endsWith("/api/run-agent") && response.request().method() === "POST");
  await job.getByRole("button", { name: "Run stock update" }).click();
  expect((await started).status()).toBe(202);
  await expect(job.getByText(/^(Finished|Failed)$/)).toBeVisible({ timeout: 60_000 });
});
