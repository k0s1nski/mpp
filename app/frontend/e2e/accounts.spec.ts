import AxeBuilder from "@axe-core/playwright";

import { expect, expectNoHorizontalScroll, json, test } from "./fixtures";

const expiring = {
  id: 5, institution_id: 1, institution: "BNP Paribas", status: "active", valid_until: "2026-12-07T10:00:00+00:00",
  days_left: 10, last_success_at: "2026-11-26T19:00:00+00:00", last_error_code: null,
  accounts: [{ id: 3, name: "Revolut", kind: "current", iban_masked: "FR76 •••• 0143" }],
};

test("net worth equals the sum of the accounts, grouped", async ({ page }) => {
  await page.goto("/#/accounts");
  await expect(page.getByRole("heading", { name: "Comptes", level: 1 })).toBeVisible();
  const panel = page.getByRole("region", { name: "Patrimoine net" });
  await expect(panel.locator(".net-worth-amount")).toHaveText("5 150,00 €");
  await expect(panel.getByRole("region", { name: "Liquidités" })).toContainText("700,00 €");
  await expect(panel.getByRole("region", { name: "Liquidités" })).toContainText("Coffre Voyage");
  await expect(panel.getByRole("region", { name: "Bourse" })).toContainText("2 350,00 €");
  await expectNoHorizontalScroll(page);
});

test("an expiring consent shows a renew banner that restarts the bank consent", async ({ page, api }) => {
  api.override("GET", "/api/banking/connections", (route) => json(route, [expiring]));
  const posted: unknown[] = [];
  api.override("POST", "/api/banking/connect", (route) => {
    posted.push(route.request().postDataJSON());
    return json(route, { url: "http://127.0.0.1:4173/#/accounts?banque=liee" });
  });
  await page.goto("/#/accounts");
  const banner = page.getByRole("alert").filter({ hasText: "L'accès à BNP Paribas expire dans 10 jours." });
  await expect(banner).toBeVisible();
  await banner.getByRole("button", { name: "Renouveler l'accès" }).click();
  await expect.poll(() => posted).toEqual([{ institution_id: 1 }]);
});

test("a sensitive connect asks for a fresh code first", async ({ page, api }) => {
  let attempts = 0;
  api.override("POST", "/api/banking/connect", (route) => {
    attempts += 1;
    if (!route.request().headers()["x-totp-code"]) return json(route, { detail: { code: "totp_required", message: "Code requis." } }, 403);
    return json(route, { url: "http://127.0.0.1:4173/#/accounts?banque=liee" });
  });
  await page.goto("/#/accounts");
  await page.getByLabel("Pays de la banque").selectOption({ label: "Lituanie" });
  await page.getByLabel("Banque", { exact: true }).selectOption({ label: "Revolut" });
  await page.getByRole("button", { name: "Relier une banque" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirmer avec votre code" });
  await dialog.getByLabel("Code à 6 chiffres").fill("123456");
  await dialog.getByRole("button", { name: "Confirmer" }).click();
  await expect.poll(() => attempts).toBe(2);
  expect(api.bodies["POST /api/banking/connect"]).toContainEqual({ aspsp_name: "Revolut", country: "LT" });
});

test("a refused application explains how to activate it", async ({ page, api }) => {
  api.override("POST", "/api/banking/connect", (route) => json(route, { detail: { code: "access_refused" } }, 422));
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: "Relier une banque" }).click();
  await expect(page.getByRole("alert")).toContainText("Activate by linking accounts");
});

test("coming back from the bank says whether it worked", async ({ page }) => {
  await page.goto("/#/accounts?banque=refusee");
  await expect(page.getByRole("alert")).toContainText("L'accès n'a pas été accordé");
});

test("connect errors explain what to configure", async ({ page, api }) => {
  api.override("POST", "/api/banking/connect", (route) => json(route, { detail: { code: "not_configured" } }, 422));
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: "Relier une banque" }).click();
  await expect(page.getByRole("alert")).toContainText("Réglages › Banques");
});

test("movement labels are shown in clear with their amounts", async ({ page, api }) => {
  api.override("GET", "/api/cash-movements", (route) => json(route, [
    { id: 2, account_id: 3, booking_date: "2026-11-25", amount: "1500.00", currency: "EUR", label: "VIR SALAIRE NOVEMBRE", counterparty: "Exemple SA", kind: "transfer", category_id: null, source: "enable_banking" },
    { id: 1, account_id: 3, booking_date: "2026-11-24", amount: "-12.40", currency: "EUR", label: "CARTE 24/11 BOULANGERIE", counterparty: null, kind: "card", category_id: null, source: "enable_banking" },
  ]));
  await page.goto("/#/cashflow");
  const table = page.getByRole("region", { name: "Mouvements (défilement)" });
  await expect(table.getByRole("row").nth(1)).toContainText("VIR SALAIRE NOVEMBRE");
  await expect(table.getByRole("row").nth(1)).toContainText("1 500,00 €");
  await expect(table.getByRole("row").nth(2)).toContainText("CARTE 24/11 BOULANGERIE");
  await expect(table.getByRole("row").nth(2)).toContainText("Carte");
  await expect(page.getByText("Entrées")).toContainText("1 500,00 €");
  await page.getByLabel("Compte").selectOption({ label: "Revolut" });
  await expect.poll(() => api.calls).toContain("GET /api/cash-movements?account_id=3");
  await expectNoHorizontalScroll(page);
});

for (const theme of ["light", "dark"] as const) {
  test(`accounts and movements pass axe in the ${theme} theme`, async ({ page, api }) => {
    api.override("GET", "/api/banking/connections", (route) => json(route, [expiring]));
    api.override("GET", "/api/cash-movements", (route) => json(route, [
      { id: 1, account_id: 3, booking_date: "2026-11-24", amount: "-12.40", currency: "EUR", label: "CARTE", counterparty: null, kind: "card", category_id: null, source: "enable_banking" },
    ]));
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    for (const hash of ["#/accounts", "#/cashflow"]) {
      await page.goto(`/${hash}`);
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.locator(".table-state")).toHaveCount(0);
      const results = await new AxeBuilder({ page }).include("#main").analyze();
      const failures = results.violations.flatMap((violation) => violation.nodes.map((node) => `${violation.id} ${node.target.join(" ")}`));
      expect(failures).toEqual([]);
    }
  });
}
