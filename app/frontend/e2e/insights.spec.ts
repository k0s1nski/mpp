import { expect, expectNoHorizontalScroll, test } from "./fixtures";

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

test("the notification link opens the month it names", async ({ page, api }) => {
  await page.goto("/#/report?mois=2026-08");
  await expect(page.getByRole("link", { name: "Bilan", exact: true })).toHaveAttribute("aria-current", "page");
  await expect.poll(() => api.calls).toContain("GET /api/reports/monthly?month=2026-08");
});

test("group targets drive the allocation panel and split a contribution", async ({ page, api }) => {
  await page.goto("/#/settings");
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
