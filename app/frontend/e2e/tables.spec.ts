import { expect, expectNoHorizontalScroll, json, test } from "./fixtures";

const trade = { account_id: 1, instrument_id: 1, unlock_date: null, note: null };

test("a purchase shows its amount and a French date", async ({ page, api }) => {
  api.override("GET", "/api/transactions", (route) => json(route, [
    { ...trade, id: 1, kind: "buy", date: "2026-07-01", quantity: "2.5", unit_price: "100.00", fees: "1.00", amount: null },
    { ...trade, id: 2, kind: "dividend", date: "2026-06-01", quantity: null, unit_price: null, fees: "0.00", amount: "12.00" },
  ]));
  await page.goto("/#/transactions");
  const rows = page.getByRole("region", { name: "Opérations (défilement)" }).getByRole("row");
  await expect(rows.nth(1)).toContainText("1 juil. 2026");
  await expect(rows.nth(1)).toContainText("250,00");
  await expect(rows.nth(2)).toContainText("12,00");
});

test("on a phone each row is a card that needs no sideways scroll", async ({ page, api }, testInfo) => {
  test.skip(testInfo.project.name !== "mobile", "phone layout");
  api.override("GET", "/api/cash-movements", (route) => json(route, [
    { id: 1, account_id: 3, booking_date: "2026-11-24", amount: "-12.40", currency: "EUR", label: "CARTE 24/11 BOULANGERIE DU PORT", counterparty: null, kind: "card", category_id: null, category_source: null, source: "enable_banking" },
  ]));
  for (const [hash, name] of [["#/cashflow", "Mouvements (défilement)"], ["#/transactions", "Opérations (défilement)"], ["#/portfolio", "Positions (défilement)"]]) {
    await page.goto(`/${hash}`);
    const table = page.getByRole("region", { name });
    await expect(table.getByRole("row").nth(1)).toBeVisible();
    expect(await table.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0);
    await expectNoHorizontalScroll(page);
  }
  for (const hash of ["#/settings", "#/settings?partie=donnees", "#/settings?partie=utilisateurs", "#/import", "#/income", "#/holding/1"]) {
    await page.goto(`/${hash}`);
    await expect(page.locator(".card-table td").first()).toBeVisible();
    const hidden = await page.locator(".card-table td").evaluateAll((cells) => cells.filter((cell) => cell.getBoundingClientRect().right > window.innerWidth).length);
    expect(hidden, hash).toBe(0);
  }
});
