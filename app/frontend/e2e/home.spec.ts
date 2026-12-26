import AxeBuilder from "@axe-core/playwright";

import { expect, expectNoHorizontalScroll, json, portfolio, test } from "./fixtures";

const freshness = { collected_at: "2026-11-26T17:50:00+00:00", status: "success", prices_until: "2026-11-26", stale: false, running: false };

test("home starts with the whole net worth and its evolution", async ({ page, api }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Votre patrimoine");
  const panel = page.getByRole("region", { name: "Patrimoine net" });
  await expect(panel.locator(".net-worth-amount")).toHaveText(/5.150,00/);
  await expect(panel.getByRole("img", { name: /Évolution du patrimoine net/ })).toBeVisible();
  await panel.getByRole("button", { name: "1 an" }).click();
  await expect.poll(() => api.calls).toContain("GET /api/accounts/history?days=365");
  await expectNoHorizontalScroll(page);
});

test("home sums up the placements and links to their page", async ({ page }) => {
  await page.goto("/");
  const summary = page.getByRole("region", { name: "Placements" });
  await expect(summary).toContainText("+400,00");
  await expect(summary.getByText("Incomplet")).toBeVisible();
  await summary.getByRole("link", { name: "Voir le détail" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Placements");
});

test("a home without any account says how to start", async ({ page, api }) => {
  api.override("GET", "/api/portfolio", (route) => json(route, { ...portfolio, positions: [], accounts: [], exposure: [], groups: [], net_worth: "0.00", net_worth_incomplete: false }));
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Aucun compte pour l'instant" })).toBeVisible();
  await page.getByRole("link", { name: "Ouvrir Comptes" }).click();
  await expect(page).toHaveURL(/#\/accounts$/);
});

test("a missing fund value is entered from the to-do list", async ({ page, api }) => {
  api.override("GET", "/api/todo", (route) => json(route, { freshness, items: [
    { code: "nav_missing", severity: "warn", title: "Valeur liquidative du fonds", detail: "Importez ou saisissez la valeur.", href: "#/import", action: "Importer", instrument_id: 3 },
  ] }));
  await page.goto("/");
  await page.getByRole("region", { name: "À faire" }).getByRole("button", { name: "Saisir la valeur" }).click();
  const dialog = page.getByRole("dialog", { name: "Valeur liquidative" });
  await dialog.getByLabel("Date").fill("2026-11-27");
  await dialog.getByLabel("Valeur par part").fill("45.50");
  await dialog.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect.poll(() => api.calls.filter((call) => call === "POST /api/instruments/3/nav").length).toBe(1);
});

test("a missing price is collected from the to-do list", async ({ page, api }) => {
  api.override("GET", "/api/todo", (route) => json(route, { freshness, items: [
    { code: "price_missing", severity: "info", title: "Cours de CW8.PA attendu", detail: "Il arrive avec la prochaine collecte.", href: "#/holding/4", action: "Voir", instrument_id: 4 },
  ] }));
  await page.goto("/");
  const panel = page.getByRole("region", { name: "À faire" });
  await panel.getByRole("button", { name: "Actualiser" }).click();
  await expect.poll(() => api.calls.filter((call) => call === "POST /api/collection/run").length).toBe(1);
  await expect(panel.getByRole("status")).toContainText("Collecte des cours");
});

test("the home page lists what needs the owner and how fresh the data is", async ({ page, api }) => {
  api.override("GET", "/api/todo", (route) => json(route, {
    freshness: { collected_at: "2026-11-24T17:50:00+00:00", status: "success", prices_until: "2026-11-24", stale: true, running: false },
    items: [
      { code: "consent_expiring", severity: "warn", title: "Accès à BNP Paribas : 5 jours restants", detail: "Renouvelez-le pour garder la synchronisation.", href: "#/accounts", action: "Renouveler" },
      { code: "import_due", severity: "info", title: "Relevé Amundi à importer", detail: "Dernier import il y a 40 jours.", href: "#/import", action: "Importer" },
    ],
  }));
  await page.goto("/");
  const panel = page.getByRole("region", { name: "À faire" });
  await expect(panel).toContainText("En retard");
  await expect(panel.getByRole("listitem")).toHaveCount(2);
  await panel.getByRole("link", { name: "Renouveler" }).click();
  await expect(page).toHaveURL(/#\/accounts$/);
});

for (const theme of ["light", "dark"]) {
  test(`home, placements and the add menu pass axe in the ${theme} theme`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("mpp-theme", value), theme);
    for (const [hash, heading] of [["#/", "Votre patrimoine"], ["#/portfolio", "Placements"], ["#/holding/1", "Airbus SE"]]) {
      await page.goto(`/${hash}`);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(heading);
      await page.getByRole("button", { name: "Ajouter", exact: true }).click();
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
      expect(results.violations).toEqual([]);
    }
  });
}
