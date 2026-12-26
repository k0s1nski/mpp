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
  const list = page.getByRole("region", { name: "Vos comptes" });
  await expect(list.getByRole("region", { name: "Liquidités" })).toContainText("700,00 €");
  await expect(list.getByRole("region", { name: "Liquidités" })).toContainText("Coffre Voyage");
  await expect(list.getByRole("region", { name: "Bourse" })).toContainText("2 350,00 €");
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
  await page.getByRole("button", { name: "Ajouter un compte" }).click();
  await page.getByRole("button", { name: /^Relier une banque/ }).click();
  await expect(page.getByLabel("Pays de la banque")).toBeFocused();
  await page.getByLabel("Pays de la banque").selectOption({ label: "Lituanie" });
  await page.getByLabel("Banque", { exact: true }).selectOption({ label: "Revolut" });
  await page.getByRole("button", { name: "Continuer vers la banque" }).click();
  const dialog = page.getByRole("dialog", { name: "Confirmer avec votre code" });
  await dialog.getByLabel("Code à 6 chiffres").fill("123456");
  await dialog.getByRole("button", { name: "Confirmer" }).click();
  await expect.poll(() => attempts).toBe(2);
  expect(api.bodies["POST /api/banking/connect"]).toContainEqual({ aspsp_name: "Revolut", country: "LT" });
});

test("a refused application explains how to activate it", async ({ page, api }) => {
  api.override("POST", "/api/banking/connect", (route) => json(route, { detail: { code: "access_refused" } }, 422));
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: "Ajouter un compte" }).click();
  await page.getByRole("button", { name: /^Relier une banque/ }).click();
  await page.getByRole("button", { name: "Continuer vers la banque" }).click();
  await expect(page.getByRole("alert")).toContainText("Activate by linking accounts");
});

test("coming back from the bank says whether it worked", async ({ page }) => {
  await page.goto("/#/accounts?banque=refusee");
  await expect(page.getByRole("alert")).toContainText("L'accès n'a pas été accordé");
});

test("connect errors explain what to configure", async ({ page, api }) => {
  api.override("POST", "/api/banking/connect", (route) => json(route, { detail: { code: "not_configured" } }, 422));
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: "Ajouter un compte" }).click();
  await page.getByRole("button", { name: /^Relier une banque/ }).click();
  await page.getByRole("button", { name: "Continuer vers la banque" }).click();
  await expect(page.getByRole("alert")).toContainText("Réglages › Banques");
});

test("the evolution follows the chosen period and says what is estimated", async ({ page, api }) => {
  await page.goto("/#/accounts");
  const panel = page.getByRole("region", { name: "Patrimoine net" });
  await expect(panel.getByRole("img", { name: /Évolution du patrimoine net/ })).toBeVisible();
  await expect(panel).toContainText("+90,00 € depuis le 29 août 2026");
  await expect(panel).toContainText("montants estimés");
  await panel.getByRole("button", { name: "1 mois" }).click();
  await expect(panel).toContainText("+30,00 €");
  await expect(panel.getByRole("button", { name: "1 mois" })).toHaveAttribute("aria-pressed", "true");
  await panel.getByRole("button", { name: "Tout" }).click();
  await expect.poll(() => api.calls).toContain("GET /api/accounts/history");
});

test("a failed evolution leaves the balances readable", async ({ page, api }) => {
  api.override("GET", "/api/accounts/history", (route) => json(route, { detail: "x" }, 500));
  await page.goto("/#/accounts");
  await expect(page.getByText("L'évolution n'a pas pu être chargée.")).toBeVisible();
  await expect(page.locator(".net-worth-amount")).toHaveText("5 150,00 €");
});

test("an account opens on its chart and can be renamed, moved and updated", async ({ page, api }) => {
  await page.goto("/#/accounts");
  const row = page.getByRole("button", { name: /^Coffre Voyage/ });
  await row.click();
  await expect(row).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("img", { name: /Évolution de Coffre Voyage/ })).toBeVisible();
  const form = page.getByRole("form", { name: "Modifier Coffre Voyage" });
  await expect(form.getByRole("button", { name: "Enregistrer" })).toBeDisabled();
  await form.getByLabel("Nouveau solde (€)").fill("abc");
  await form.getByRole("button", { name: "Enregistrer" }).click();
  await expect(form.getByRole("alert")).toContainText("Saisissez un montant");
  await form.getByLabel("Nouveau solde (€)").fill("350,50");
  await form.getByLabel("Regroupement").selectOption({ label: "Épargne" });
  await form.getByRole("button", { name: "Enregistrer" }).click();
  await expect.poll(() => api.bodies["PATCH /api/accounts/4"]).toEqual([{ asset_group_id: 2, manual_balance: "350.50" }]);
  await expect(page.getByRole("region", { name: "Épargne", exact: true })).toContainText("350,50 €");
});

test("a linked account shows its latest movements and leads to all of them", async ({ page, api }) => {
  api.override("GET", "/api/accounts", (route) => json(route, [
    { id: 3, name: "Courant", kind: "current", broker: "Banque", asset_group_id: 1, parent_account_id: null, balance_source: "reported", manual_balance: null },
  ]));
  api.override("GET", "/api/cash-movements", (route) => json(route, [
    { id: 1, account_id: 3, booking_date: "2026-11-24", amount: "-12.40", currency: "EUR", label: "CARTE BOULANGERIE", counterparty: null, kind: "card", category_id: null, source: "enable_banking" },
  ]));
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: /^Courant/ }).click();
  const recent = page.getByRole("region", { name: "Derniers mouvements de Courant" });
  await expect(recent).toContainText("CARTE BOULANGERIE");
  await expect(recent).toContainText("24 nov. 2026");
  await recent.getByRole("link", { name: "Voir tous les mouvements" }).click();
  await expect(page.getByLabel("Compte", { exact: true })).toHaveValue("3");
});

test("an account is created by hand from the same button", async ({ page, api }) => {
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: "Ajouter un compte" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("link", { name: /Importer un relevé/ })).toHaveAttribute("href", "#/import");
  await expect(dialog.getByRole("button", { name: /^Relier une banque/ })).toBeFocused();
  await dialog.getByRole("button", { name: /^Créer un compte à la main/ }).click();
  await expect(dialog.getByLabel("Nom du compte")).toBeFocused();
  await dialog.getByLabel("Nom du compte").fill("Livret A");
  await dialog.getByLabel("Établissement").fill("Banque");
  await dialog.getByLabel("Solde actuel (€)").fill("mille");
  await dialog.getByRole("button", { name: "Créer le compte" }).click();
  await expect(dialog.getByRole("alert")).toContainText("Saisissez le solde actuel");
  await dialog.getByLabel("Solde actuel (€)").fill("1 500,50");
  await dialog.getByRole("button", { name: "Créer le compte" }).click();
  await expect(page.getByRole("status")).toContainText("« Livret A » est ajouté.");
  await expect(page.getByRole("button", { name: /^Livret A/ })).toContainText("1 500,50 €");
  expect(api.bodies["POST /api/accounts"]).toEqual([{ name: "Livret A", kind: "savings", broker: "Banque", manual_balance: "1500.50" }]);
});

test("an employee savings account asks for its plan, not a balance", async ({ page, api }) => {
  await page.goto("/#/accounts");
  await page.getByRole("button", { name: "Ajouter un compte" }).click();
  await page.getByRole("button", { name: /^Créer un compte à la main/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Type de compte").selectOption("employee_savings");
  await expect(dialog.getByLabel("Solde actuel (€)")).toHaveCount(0);
  await dialog.getByLabel("Dispositif").selectOption("pereco");
  await dialog.getByLabel("Nom du compte").fill("Retraite");
  await dialog.getByLabel("Établissement").fill("Amundi");
  await dialog.getByRole("button", { name: "Créer le compte" }).click();
  await expect.poll(() => api.bodies["POST /api/accounts"]).toEqual([{ name: "Retraite", kind: "employee_savings", broker: "Amundi", plan: "pereco" }]);
});

test("linked banks can be synchronised and unlinked", async ({ page, api }) => {
  let linked = true;
  api.override("GET", "/api/banking/connections", (route) => json(route, [{ ...expiring, days_left: 60, status: linked ? "active" : "revoked" }]));
  api.override("DELETE", "/api/banking/connections/5", (route) => { linked = false; return route.fulfill({ status: 204 }); });
  await page.goto("/#/accounts");
  const banks = page.getByRole("region", { name: "Banques reliées" });
  await expect(banks).toContainText("Synchronisée le 26 nov.");
  await banks.getByRole("button", { name: "Synchroniser" }).click();
  await expect.poll(() => api.calls).toContain("POST /api/collection/banks");
  await banks.getByRole("button", { name: "Délier BNP Paribas" }).click();
  await page.getByRole("dialog", { name: "Délier BNP Paribas ?" }).getByRole("button", { name: "Délier" }).click();
  await expect(banks).toContainText("Aucune banque reliée.");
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
  await page.getByLabel("Compte").selectOption({ label: "Revolut" });
  await expect.poll(() => api.calls).toContain("GET /api/cash-movements?date_from=2026-11-01&date_to=2026-11-30&account_id=3&limit=200&offset=0");
  await expectNoHorizontalScroll(page);
});

test("movements are filed by category and a choice files the same counterparty", async ({ page, api }) => {
  api.override("GET", "/api/cash-movements", (route) => json(route, [
    { id: 1, account_id: 3, booking_date: "2026-11-24", amount: "-12.40", currency: "EUR", label: "CB CARREFOUR", counterparty: "Carrefour", kind: "card", category_id: 1, category_source: "auto", source: "enable_banking" },
    { id: 2, account_id: 3, booking_date: "2026-11-23", amount: "-30.00", currency: "EUR", label: "CB CHEZ PAUL", counterparty: "Chez Paul", kind: "card", category_id: null, category_source: null, source: "enable_banking" },
  ]));
  api.override("GET", "/api/cash-movements/summary", (route) => json(route, {
    month: "2026-11", income: "0.00", spending: "-42.40",
    categories: [{ category_id: null, name: null, is_transfer: false, amount: "-30.00", count: 1 }, { category_id: 1, name: "Alimentation", is_transfer: false, amount: "-12.40", count: 1 }],
  }));
  api.override("PATCH", /^\/api\/cash-movements\/\d+$/, (route) => json(route, { movement: {}, similar_updated: 3 }));
  await page.goto("/#/cashflow");
  await expect(page.getByRole("heading", { name: /Budget de novembre 2026/ })).toBeVisible();
  await expect(page.getByRole("list", { name: "Dépenses par catégorie" })).toContainText("Alimentation");
  await expect(page.getByLabel("Catégorie de CB CARREFOUR")).toHaveValue("1");
  await page.getByLabel("Catégorie de CB CHEZ PAUL").selectOption({ label: "Restaurants et cafés" });
  await expect(page.getByRole("status")).toContainText("ainsi que 3 mouvements du même tiers");
  expect(api.bodies["PATCH /api/cash-movements/2"]).toEqual([{ category_id: 2, apply_to_similar: true }]);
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
      if (hash === "#/accounts") await page.getByRole("button", { name: /^Coffre Voyage/ }).click();
      const results = await new AxeBuilder({ page }).include("#main").analyze();
      const failures = results.violations.flatMap((violation) => violation.nodes.map((node) => `${violation.id} ${node.target.join(" ")}`));
      expect(failures).toEqual([]);
    }
  });
}
