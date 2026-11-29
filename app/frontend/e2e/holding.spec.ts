import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test.describe("Valeur", () => {
  test("shows all reasons on the holding page", async ({ page }) => {
    await page.goto("/#/holding/1");
    await expect(page.getByRole("heading", { level: 1, name: "Airbus SE" })).toBeVisible();
    const card = page.getByRole("region", { name: "Signal" });
    await expect(card.getByText("Zone d'achat")).toBeVisible();
    await expect(card.getByText("Score +3")).toBeVisible();
    await expect(card.getByRole("listitem")).toHaveCount(3);
    await expect(card.getByText("Sous votre seuil d'achat de 115 €")).toBeVisible();
    await expect(page.getByRole("region", { name: "Événements à venir" }).getByText("Résultats")).toBeVisible();
  });

  test("draws the averages and the owner's levels on the chart", async ({ page }) => {
    await page.goto("/#/holding/1");
    const chart = page.locator(".price-panel");
    await expect(chart.getByRole("img", { name: /Cours de AIR\.PA/ })).toBeVisible();
    await expect(chart.locator(".chart-overlay")).toHaveCount(2);
    await expect(chart.locator(".chart-reference text")).toHaveText(["Seuil d'achat 115,00 €"]);
  });

  test("saves a sell-above level and draws it on the chart", async ({ page, api }) => {
    await page.goto("/#/holding/1");
    const form = page.getByRole("form", { name: "Vos niveaux" });
    await expect(form.getByLabel("Seuil d'achat (€)")).toHaveValue("115");
    await form.getByLabel("Objectif de vente (€)").fill("160");
    await form.getByRole("button", { name: "Enregistrer les niveaux" }).click();
    await expect(form.getByRole("status")).toHaveText("Niveaux enregistrés.");
    expect(api.bodies["PUT /api/holdings/1/rule"]).toEqual([
      { target_weight_pct: null, buy_below: 115, sell_above: 160, stop: null, note: "Renforcer sous 115" },
    ]);
    await expect(page.locator(".price-panel .chart-reference text")).toHaveText(["Seuil d'achat 115,00 €", "Objectif de vente 160,00 €"]);
  });

  test("labels FCPE value as an estimate and explains locked units", async ({ page }) => {
    await page.goto("/#/holding/3");
    await expect(page.getByText(/estimation au/)).toBeVisible();
    await expect(page.getByRole("region", { name: "Signal" }).getByText("Parts bloquées jusqu'au 2029-06-01")).toBeVisible();
    await expect(page.getByText("Cours suivi : SOP.PA")).toBeVisible();
  });

  test("unknown holding links back to the portfolio", async ({ page }) => {
    await page.goto("/#/holding/999");
    await expect(page.getByRole("heading", { name: "Valeur inconnue" })).toBeVisible();
    await page.getByRole("link", { name: "Retour au portefeuille" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Votre portefeuille" })).toBeVisible();
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/holding/1");
    await expect(page.getByRole("region", { name: "Signal" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
