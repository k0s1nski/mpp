import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, expectNoHorizontalScroll, flows, json, test, type ApiMock } from "./fixtures";

const movement = (id: number, label: string, amount = "-12.40") => ({
  id, account_id: 3, booking_date: "2026-11-24", amount, currency: "EUR", label, counterparty: null, kind: "card",
  category_id: 1, category_source: "auto", source: "enable_banking",
});
const line = { is_transfer: false, count: 3, previous_amount: "0.00", limit: null };
const summary = {
  month: "2026-11", income: "2500.00", spending: "-515.00",
  previous: { start: "2026-10-01", end: "2026-10-27", income: "2500.00", spending: "-480.00" },
  categories: [
    { ...line, category_id: 1, name: "Alimentation", amount: "-430.00", previous_amount: "-400.00", limit: "400.00" },
    { ...line, category_id: 2, name: "Restaurants et cafés", amount: "-85.00", previous_amount: "-80.00", limit: "150.00" },
    { ...line, category_id: 14, name: "Virements internes", is_transfer: true, amount: "-300.00" },
  ],
};
const recurring = [
  { name: "Loyer", account_id: 3, category_id: null, cadence: "monthly", amount: "800.00", previous_amount: null, last_date: "2026-11-05", next_date: "2026-12-05", yearly: "9600.00" },
  { name: "Musique", account_id: 3, category_id: null, cadence: "yearly", amount: "120.00", previous_amount: "110.00", last_date: "2026-03-05", next_date: "2027-03-05", yearly: "120.00" },
];

function fill(api: ApiMock) {
  api.override("GET", "/api/cash-movements", (route) => json(route, [movement(1, "CB CARREFOUR")]));
  api.override("GET", "/api/cash-movements/summary", (route) => json(route, summary));
  api.override("GET", "/api/cash-movements/trend", (route) => json(route, flows));
  api.override("GET", "/api/cash-movements/recurring", (route) => json(route, recurring));
}

const movements = (page: Page) => page.getByRole("region", { name: "Mouvements (défilement)" });

test("the month is compared with the one before and marks a passed limit", async ({ page, api }) => {
  fill(api);
  await page.goto("/#/cashflow");
  await expect(page.getByText(/35,00\s€ de plus dépensés que du 1 oct\. 2026 au 27 oct\. 2026/)).toBeVisible();
  const lines = page.getByRole("list", { name: "Dépenses par catégorie" }).getByRole("listitem");
  await expect(lines).toHaveCount(2);
  await expect(lines.nth(0)).toContainText("Dépassé");
  await expect(lines.nth(0)).toContainText(/430,00\s€ sur 400,00/);
  await expect(lines.nth(0)).toContainText("+30,00");
  await expect(lines.nth(1)).not.toContainText("Dépassé");
  await expectNoHorizontalScroll(page);
});

test("a limit is typed, checked and removed", async ({ page, api }) => {
  fill(api);
  api.override("GET", "/api/categories", (route) => json(route, [
    { id: 1, name: "Alimentation", is_transfer: false, seed_key: "groceries", limit: "400.00" },
    { id: 9, name: "Revenus", is_transfer: false, seed_key: "income", limit: null },
    { id: 14, name: "Virements internes", is_transfer: true, seed_key: "transfers", limit: null },
  ]));
  api.override("PUT", "/api/categories/1/limit", (route) => json(route, { category_id: 1, limit: null }));
  await page.goto("/#/cashflow");
  await page.getByRole("button", { name: "Fixer des plafonds" }).click();
  const editor = page.getByRole("group", { name: "Plafonds par mois" });
  await expect(editor.getByRole("textbox")).toHaveCount(1);
  const field = editor.getByLabel("Alimentation");
  await expect(field).toHaveValue("400");
  await field.fill("beaucoup");
  await field.press("Enter");
  await expect(page.getByRole("alert")).toContainText("supérieur à zéro");
  expect(api.bodies["PUT /api/categories/1/limit"]).toBeUndefined();
  await field.fill("450,50");
  await field.press("Enter");
  await expect.poll(() => api.bodies["PUT /api/categories/1/limit"]).toEqual([{ amount: "450.50" }]);
  await field.fill("");
  await field.press("Enter");
  await expect.poll(() => api.bodies["PUT /api/categories/1/limit"]?.at(-1)).toEqual({ amount: null });
});

test("a month opens from the chart, which stays on the last twelve", async ({ page, api }) => {
  fill(api);
  await page.goto("/#/cashflow");
  const chart = page.getByRole("list", { name: "Revenus et dépenses par mois" });
  await expect(chart.getByRole("button")).toHaveCount(12);
  await expect(chart.getByRole("button", { name: /^nov\. 2026/ })).toHaveAttribute("aria-pressed", "true");
  await chart.getByRole("button", { name: /^mai 2026 : revenus 2/ }).click();
  await expect(page.getByRole("heading", { name: "Budget de mai 2026" })).toBeVisible();
  await expect.poll(() => api.calls).toContain("GET /api/cash-movements/summary?month=2026-05");
  expect(api.calls.filter((call) => call.includes("/trend"))).not.toContain("GET /api/cash-movements/trend?month=2026-05");
});

test("recurring payments show their cost, change and next date", async ({ page, api }) => {
  fill(api);
  await page.goto("/#/cashflow");
  const panel = page.getByRole("region", { name: "Paiements récurrents" });
  await expect(panel).toContainText(/Environ 810,00\s€ par mois, 9\s720,00\s€ par an/);
  await expect(panel.getByRole("listitem").nth(1)).toContainText("110,00");
  await expect(panel.getByRole("listitem").nth(1)).toContainText("prochain vers le 5 mars 2027");
});

test("a search covers every month and stays out of the address", async ({ page, api }) => {
  fill(api);
  api.override("POST", "/api/cash-movements/search", (route) => json(route, [movement(9, "CB CAFE DU PORT")]));
  await page.goto("/#/cashflow");
  await page.getByLabel("Rechercher un mouvement").fill("café");
  await expect(page.getByRole("heading", { name: "Recherche « café »" })).toBeVisible();
  await expect(movements(page)).toContainText("CB CAFE DU PORT");
  expect(api.bodies["POST /api/cash-movements/search"]).toEqual([{ text: "café", account_id: null, uncategorised: false, limit: 200, offset: 0 }]);
  await page.getByLabel("Rechercher un mouvement").fill("");
  await expect(movements(page)).toContainText("CB CARREFOUR");
});

test("unfiled movements are filtered and long months continue", async ({ page, api }) => {
  fill(api);
  api.override("GET", "/api/cash-movements", (route) => {
    const query = new URL(route.request().url()).searchParams;
    if (query.get("uncategorised")) return json(route, []);
    const count = query.get("offset") === "0" ? 200 : 5;
    return json(route, Array.from({ length: count }, (_, index) => movement(Number(query.get("offset")) + index + 1, `CB ${index}`)));
  });
  await page.goto("/#/cashflow");
  await expect(movements(page).getByRole("row")).toHaveCount(201);
  await page.getByRole("button", { name: "Afficher la suite" }).click();
  await expect(movements(page).getByRole("row")).toHaveCount(206);
  await expect(page.getByRole("button", { name: "Afficher la suite" })).toHaveCount(0);
  await page.getByLabel("Non classés seulement").check();
  await expect(page.getByText("Tous les mouvements du mois sont classés.")).toBeVisible();
});

test("movements and operations export as CSV", async ({ page, api }) => {
  fill(api);
  await page.goto("/#/cashflow");
  await expect(page.getByRole("link", { name: "Exporter le mois" })).toHaveAttribute("href", "/api/cash-movements/export?date_from=2026-11-01&date_to=2026-11-30");
  await page.getByLabel("Compte").selectOption({ label: "Revolut" });
  await expect(page.getByRole("link", { name: "Tout exporter" })).toHaveAttribute("href", "/api/cash-movements/export?account_id=3");
  await page.goto("/#/transactions");
  await expect(page.getByRole("link", { name: "Exporter" })).toHaveAttribute("href", "/api/transactions/export");
});

for (const theme of ["light", "dark"] as const) {
  test(`budget and yearly report pass axe in the ${theme} theme`, async ({ page, api }) => {
    fill(api);
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.goto("/#/cashflow");
    await page.getByRole("button", { name: "Fixer des plafonds" }).click();
    const check = async () => {
      const results = await new AxeBuilder({ page }).include("#main").analyze();
      expect(results.violations.flatMap((violation) => violation.nodes.map((node) => `${violation.id} ${node.target.join(" ")}`))).toEqual([]);
    };
    await expect(movements(page)).toBeVisible();
    await check();
    if (process.env.ZZ) await page.screenshot({ path: `/tmp/zz-budget-${theme}-${page.viewportSize()?.width}.png`, fullPage: true });
    await page.goto("/#/report");
    await page.getByRole("button", { name: "Année", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Mois par mois" })).toBeVisible();
    await check();
    if (process.env.ZZ) await page.screenshot({ path: `/tmp/zz-report-${theme}-${page.viewportSize()?.width}.png`, fullPage: true });
  });
}
