import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";

import { expect, expectNoHorizontalScroll, json, test, type ApiMock } from "./fixtures";

/** Invented rows; the API answer the page renders (ADR 0020). */
const CSV = '"datetime","date","account_type"\n"2026-03-03T10:00:00Z","2026-03-03","DEFAULT"\n';
const preview = {
  batch_id: 12, source: "trade_republic_csv", rows_total: 5, new: 2, duplicates: 1, ignored: 2,
  period_start: "2026-03-02", period_end: "2026-07-01",
  warnings: [{ row_number: 11, code: "unknown_type", severity: "warning" }],
  targets: [{ key: "cto", suggested_account_id: 1 }],
  rows: [
    { row_number: 3, key: "cto", kind: "buy", date: "2026-03-03", name: "ACME SA", isin: "FR0000000001", quantity: "10", unit_price: "5", amount: null, unlock_date: null, duplicate: true },
    { row_number: 4, key: "cto", kind: "sell", date: "2026-04-10", name: "ACME SA", isin: "FR0000000001", quantity: "4", unit_price: "6", amount: null, unlock_date: null, duplicate: false },
    { row_number: 5, key: "cto", kind: "dividend", date: "2026-05-15", name: "ACME SA", isin: "FR0000000001", quantity: null, unit_price: null, amount: "2.54", unlock_date: null, duplicate: false },
  ],
  positions: [],
  openings: [],
};

function mockImports(api: ApiMock, uploads: string[]) {
  api.override("POST", "/api/imports/preview", (route) => {
    uploads.push(route.request().postData() ?? "");
    return json(route, preview);
  });
  api.override("POST", "/api/imports/12/confirm", (route) => {
    uploads.push(route.request().postData() ?? "");
    return json(route, { batch_id: 12, created: 2, duplicates: 1, ignored: 2 });
  });
}

async function dropFile(page: Page) {
  const zone = page.getByRole("group", { name: "Déposer le fichier" });
  const transfer = await page.evaluateHandle((text) => {
    const data = new DataTransfer();
    data.items.add(new File([text], "export.csv", { type: "text/csv" }));
    return data;
  }, CSV);
  await zone.dispatchEvent("drop", { dataTransfer: transfer });
  await expect(zone).toContainText("export.csv");
}

test("drop a Trade Republic file, check the preview, confirm", async ({ page, api }) => {
  const uploads: string[] = [];
  mockImports(api, uploads);
  await page.goto("/#/import");
  await expect(page.getByRole("heading", { name: "Importer un relevé" })).toBeVisible();
  await dropFile(page);

  const panel = page.getByRole("region", { name: "Aperçu" });
  await expect(panel.getByText("2 nouvelles lignes · 1 déjà importée · 2 mouvements d'espèces ignorés")).toBeVisible();
  await expect(panel.getByRole("list", { name: "Lignes à vérifier" })).toContainText("Ligne 11 : type d'opération inconnu");
  const rows = panel.getByRole("table", { name: "Lignes du fichier" }).getByRole("row");
  await expect(rows).toHaveCount(4);
  await expect(rows.nth(1)).toContainText("Déjà importée");
  await expect(rows.nth(2)).toContainText("Vente");
  await expect(panel.getByLabel("Compte pour les lignes Compte-titres")).toHaveValue("1");
  // ADR 0025: dropping the file previews it at once, and the server recognises the export.
  expect(uploads).toHaveLength(1);
  expect(uploads[0]).toContain('name="source"');
  expect(uploads[0]).toContain("auto");
  await expectNoHorizontalScroll(page);

  await panel.getByRole("button", { name: "Confirmer l'import" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Import terminé" })).toHaveText(
    "Import terminé : 2 lignes ajoutées, 1 déjà présente, 2 ignorées.");
  expect(uploads[1]).toContain('{"cto":1}');
  expect(uploads[1]).toContain("export.csv");
  await expect(page.getByRole("region", { name: "Aperçu" })).toHaveCount(0);
});

test("a recognised file with remembered accounts imports in one click", async ({ page, api }) => {
  const uploads: string[] = [];
  mockImports(api, uploads);
  api.override("POST", "/api/imports/preview", (route) => {
    uploads.push(route.request().postData() ?? "");
    return json(route, { ...preview, detected: true, ready: true });
  });
  api.override("POST", "/api/imports/12/confirm", (route) => {
    uploads.push(route.request().postData() ?? "");
    return json(route, { batch_id: 12, created: 2, duplicates: 1, ignored: 2, refreshing: true });
  });
  await page.goto("/#/import");
  await dropFile(page);
  const panel = page.getByRole("region", { name: "Aperçu" });
  await expect(panel.getByText("Format reconnu : Trade Republic · export des transactions (CSV).")).toBeVisible();
  await panel.getByRole("button", { name: "Importer maintenant" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Import terminé" })).toContainText(
    "Les cours et les signaux se mettent à jour en arrière-plan.");
  expect(uploads[1]).toContain('{"cto":1}');
});

test("a first import offers to create the missing PEA account", async ({ page, api }) => {
  const uploads: string[] = [];
  mockImports(api, uploads);
  api.override("POST", "/api/imports/preview", (route) => json(route, {
    ...preview, targets: [{ key: "cto", suggested_account_id: 1 }, { key: "pea", suggested_account_id: null }],
  }));
  await page.goto("/#/import");
  await dropFile(page);
  const panel = page.getByRole("region", { name: "Aperçu" });
  await expect(panel.getByRole("button", { name: "Créer le compte Compte-titres" })).toHaveCount(0);
  await panel.getByRole("button", { name: "Créer le compte PEA" }).click();
  await expect.poll(() => api.bodies["POST /api/accounts"]).toEqual([{ name: "Trade Republic PEA", kind: "pea", broker: "Trade Republic" }]);
  await expect(panel.getByLabel("Compte pour les lignes PEA")).toHaveValue("9");
  await expect(panel.getByRole("button", { name: "Créer le compte PEA" })).toHaveCount(0);
});

test("a refused confirm explains why and saves nothing", async ({ page, api }) => {
  mockImports(api, []);
  api.override("POST", "/api/imports/12/confirm", (route) =>
    json(route, { detail: { code: "negative_holdings", row_number: 4 } }, 422));
  await page.goto("/#/import");
  await dropFile(page);
  await page.getByRole("button", { name: "Confirmer l'import" }).click();
  await expect(page.getByRole("alert")).toContainText("rien n'a été enregistré");
});

test("Amundi holdings ask for the statement date and opening costs", async ({ page, api }) => {
  const uploads: string[] = [];
  api.override("POST", "/api/imports/preview", (route) => {
    uploads.push(route.request().postData() ?? "");
    return json(route, {
      ...preview, source: "amundi_positions", new: 1, duplicates: 0, ignored: 0, warnings: [], rows: [],
      targets: [{ key: "pee", suggested_account_id: 2 }],
      positions: [{ key: "pee", name: "FCPE ACTIONS EXEMPLE", units: "12.5", nav: "42", unlock_date: "2030-12-01" }],
      openings: [{ index: 0, key: "pee", name: "FCPE ACTIONS EXEMPLE", units: "12.5", nav: "42", unlock_date: "2030-12-01" }],
    });
  });
  api.override("POST", "/api/imports/12/confirm", (route) => {
    uploads.push(route.request().postData() ?? "");
    return json(route, { batch_id: 12, created: 2, duplicates: 0, ignored: 0 });
  });
  await page.goto("/#/import");
  await page.getByText("Le format n'est pas reconnu ?").click();
  await page.getByLabel("Format").selectOption("amundi_positions");
  await page.getByLabel("Date du relevé").fill("2026-11-20");
  await dropFile(page);
  expect(uploads[0]).toContain("2026-11-20");
  const cost = page.getByLabel("Coût de FCPE ACTIONS EXEMPLE");
  await expect(cost).toHaveValue("525.00");
  await cost.fill("480");
  await page.getByRole("button", { name: "Confirmer l'import" }).click();
  await expect(page.getByText("Import terminé : 2 lignes ajoutées")).toBeVisible();
  expect(uploads[1]).toContain('{"0":"480"}');
  expect(uploads[1]).toContain('{"pee":2}');
});

for (const theme of ["light", "dark"] as const) {
  test(`the import preview passes axe in the ${theme} theme`, async ({ page, api }) => {
    mockImports(api, []);
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.goto("/#/import");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await dropFile(page);
      await expect(page.getByRole("region", { name: "Aperçu" })).toBeVisible();
    const results = await new AxeBuilder({ page }).include("#main").analyze();
    const failures = results.violations.flatMap((violation) => violation.nodes.map((node) => `${violation.id} ${node.target.join(" ")}`));
    expect(failures).toEqual([]);
  });
}
