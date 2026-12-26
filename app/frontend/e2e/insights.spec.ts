import { expect, expectNoHorizontalScroll, feesReport, income, json, monthlyReport, test } from "./fixtures";

test("Revenus et frais shows dividends, yield on cost and fees", async ({ page }) => {
  await page.goto("/#/income");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Revenus et frais");
  const dividends = page.getByRole("region", { name: "Dividendes", exact: true });
  await expect(dividends.getByText("Dividendes nets 2026").locator("..")).toContainText("18,00");
  await expect(page.getByRole("region", { name: "Rendement par valeur (défilement)" }).getByRole("row", { name: /AIR\.PA/ })).toContainText("1,80 %");
  await expect(page.getByRole("region", { name: "À venir" })).toContainText("Détachement du dividende");
  await expect(page.getByRole("region", { name: "Frais", exact: true }).getByText("Frais payés 2026").locator("..")).toContainText("9,00");
  await expect(page.getByText("Taux à saisir pour 1 fonds")).toBeVisible();
  await expectNoHorizontalScroll(page);
});

test("entering a fund's ongoing charges estimates their yearly cost", async ({ page, api }) => {
  await page.goto("/#/income");
  await expect(page.getByText("Taux à saisir pour 1 fonds")).toBeVisible();
  const rate = page.getByLabel("Frais courants de FCPE Sopra Steria Actions en pourcentage par an");
  await rate.fill("0,5");
  await rate.press("Enter");
  await expect.poll(() => api.bodies["PATCH /api/instruments/3"]).toEqual([{ ongoing_charges_pct: "0.5" }]);
  await expect(page.getByRole("region", { name: "Frais courants des fonds" }).getByRole("row", { name: /FCPE-SOPRA/ })).toContainText("9,00");
  await expect(page.getByText("Sur 10 ans à ce rythme").locator("..")).toContainText("90,00");
});

test("an invalid charges rate is refused before reaching the API", async ({ page, api }) => {
  await page.goto("/#/income");
  await expect(page.getByText("Taux à saisir pour 1 fonds")).toBeVisible();
  const rate = page.getByLabel("Frais courants de FCPE Sopra Steria Actions en pourcentage par an");
  await rate.fill("douze");
  await rate.press("Enter");
  await expect(page.getByRole("alert")).toContainText("0,35");
  expect(api.bodies["PATCH /api/instruments/3"]).toBeUndefined();
});

test("Bilan opens the last full month and moves between months", async ({ page, api }) => {
  await page.goto("/#/report");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Octobre 2026");
  await expect(page.getByText("Patrimoine net fin de mois").locator("..")).toContainText("5 250,00");
  await expect(page.getByText("Taux d'épargne 24,0 %")).toBeVisible();
  await expect(page.getByRole("list", { name: "Principales dépenses" })).toContainText("Logement");
  await expect(page.getByRole("button", { name: "Mois suivant" })).toBeEnabled();
  await page.getByRole("button", { name: "Mois précédent" }).click();
  await expect.poll(() => api.calls).toContain("GET /api/reports/monthly?month=2026-09");
  await expectNoHorizontalScroll(page);
});

test("Bilan shows a whole year and opens one of its months", async ({ page, api }) => {
  await page.goto("/#/report");
  await page.getByRole("group", { name: "Durée du bilan" }).getByRole("button", { name: "Année" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("2026");
  await expect(page.getByText("Patrimoine net fin d'année")).toBeVisible();
  await expect(page.getByRole("button", { name: "Année suivante" })).toBeDisabled();
  const months = page.getByRole("list", { name: "Revenus et dépenses par mois" });
  await expect(months.getByRole("button")).toHaveCount(11); // December has not started
  await page.getByRole("button", { name: "Année précédente" }).click();
  await expect.poll(() => api.calls).toContain("GET /api/reports/yearly?year=2025");
  await expectNoHorizontalScroll(page);
  await months.getByRole("button", { name: /^mars 2026/ }).click();
  await expect.poll(() => api.calls).toContain("GET /api/reports/monthly?month=2026-03");
});

test("the notification link opens the month it names", async ({ page, api }) => {
  await page.goto("/#/report?mois=2026-08");
  await expect(page.getByRole("link", { name: "Bilan", exact: true })).toHaveAttribute("aria-current", "page");
  await expect.poll(() => api.calls).toContain("GET /api/reports/monthly?month=2026-08");
});

test("group targets drive the allocation panel and split a contribution", async ({ page, api }) => {
  await page.goto("/#/settings?partie=donnees");
  const section = page.getByRole("region", { name: "Regroupements" });
  const cash = section.getByLabel("Cible de Liquidités en pourcentage du patrimoine");
  await cash.fill("cent dix");
  await cash.press("Enter");
  await expect(section.getByRole("alert")).toContainText("entre 0 et 100");
  expect(api.bodies["PATCH /api/groups/1"]).toBeUndefined();
  const bourse = section.getByLabel("Cible de Bourse en pourcentage du patrimoine");
  await bourse.fill("60");
  await bourse.press("Enter");
  await expect.poll(() => api.bodies["PATCH /api/groups/3"]).toEqual([{ target_pct: "60" }]);

  await page.goto("/");
  const panel = page.getByRole("region", { name: "Allocation cible" });
  await expect(panel.getByRole("row", { name: /Bourse/ })).toContainText("60 %");
  await expect(panel.getByRole("row", { name: /Bourse/ })).toContainText("Ajouter");
  await panel.getByLabel("Nouvel apport").fill("500");
  await panel.getByRole("button", { name: "Répartir" }).click();
  await expect.poll(() => api.calls).toContain("GET /api/portfolio/allocation?contribution=500.00");
  await expect(panel.getByRole("columnheader", { name: /Apport de 500,00/ })).toBeVisible();
});

test("a year without dividends or fees says so, and a viewer cannot edit rates", async ({ page, api }) => {
  const zero = "0.00";
  api.override("GET", "/api/income", (route) => json(route, {
    ...income, received: { net: zero, gross: zero, withholding: zero, reinvested: zero, count: 0 }, last_12m_net: zero, next_12m_net: zero,
    months: income.months.map((month) => ({ ...month, net: zero, gross: zero })), holdings: [], expected: [], upcoming_events: [], payments: [],
  }));
  const noFees = { brokerage: zero, transaction_tax: zero, withholding: zero, account_fees: zero, bank_fees: zero, total: zero };
  api.override("GET", "/api/fees", (route) => json(route, { ...feesReport, paid: noFees, accounts: [], funds: [], missing_charges: [] }));
  await page.goto("/#/income");
  await expect(page.getByText("Aucun dividende reçu en 2026")).toBeVisible();
  await expect(page.getByText("Aucune valeur détenue n'a versé de dividende")).toBeVisible();
  await expect(page.getByText("Aucun frais enregistré en 2026.")).toBeVisible();
  await expect(page.getByText("Aucun fonds détenu.")).toBeVisible();
  await expect(page.getByRole("region", { name: "À venir" })).toHaveCount(0);
  await page.getByRole("button", { name: "Année précédente" }).click();
  await expect.poll(() => api.calls).toContain("GET /api/income?year=2025");
  await expect(page.getByRole("button", { name: "Année suivante" })).toBeEnabled();
});

test("an empty month and a failing report are explained", async ({ page, api }) => {
  const zero = "0.00";
  api.override("GET", "/api/reports/monthly", (route) => {
    const month = new URL(route.request().url()).searchParams.get("month");
    if (month === "2026-09") return json(route, { detail: "Le serveur ne répond pas." }, 500);
    return json(route, {
      ...monthlyReport, net_worth: { ...monthlyReport.net_worth, incomplete: true, manual_balances: true },
      dividends: { net: "12.00", count: 1, lines: [{ date: "2026-10-15", symbol: "AIR.PA", net: "12.00" }] },
      fees: { brokerage: zero, transaction_tax: zero, withholding: zero, account_fees: zero, bank_fees: zero, total: zero },
      cash: { income: zero, spending: zero, saved: zero, savings_rate_pct: null, top_spending: [] }, movers: { up: [], down: [] },
    });
  });
  await page.goto("/#/report");
  await expect(page.getByText("Aucun revenu bancaire ce mois-ci")).toBeVisible();
  await expect(page.getByText("Aucune dépense classée ce mois-ci.")).toBeVisible();
  await expect(page.getByText("Pas assez de cours ce mois-ci")).toBeVisible();
  await expect(page.getByText("Aucun frais ce mois-ci.")).toBeVisible();
  await expect(page.getByText("Les soldes saisis à la main")).toBeVisible();
  await expect(page.getByRole("region", { name: "Dividendes reçus" })).toContainText("15/10 · AIR.PA");
  await page.getByRole("button", { name: "Mois précédent" }).click();
  await expect(page.getByRole("alert")).toContainText("Le serveur ne répond pas.");
  await page.getByRole("button", { name: "Mois suivant" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Octobre 2026");
});

test("a contribution larger than the gaps leaves an unallocated rest, and bad amounts are refused", async ({ page, api }) => {
  await page.goto("/#/settings?partie=donnees");
  const target = page.getByRole("region", { name: "Regroupements" }).getByLabel("Cible de Bourse en pourcentage du patrimoine");
  await target.fill("50");
  await target.press("Enter");
  await expect.poll(() => api.bodies["PATCH /api/groups/3"]).toEqual([{ target_pct: "50" }]);
  await page.goto("/");
  const panel = page.getByRole("region", { name: "Allocation cible" });
  await panel.getByLabel("Nouvel apport").fill("beaucoup");
  await panel.getByRole("button", { name: "Répartir" }).click();
  await expect(panel.getByRole("alert")).toContainText("500,50");
  await panel.getByRole("button", { name: "Fermer le message" }).click();
  await panel.getByLabel("Nouvel apport").fill("100 000");
  await panel.getByRole("button", { name: "Répartir" }).click();
  await expect(panel.getByText(/Reste non réparti/)).toBeVisible();
});
