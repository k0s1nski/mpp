import { expect, expectNoHorizontalScroll, holdingDetail, json, test } from "./fixtures";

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
    await expect(chart.locator(".chart-reference text")).toHaveText([/Prix de revient/, "Seuil d'achat 115,00 €"]);
  });

  test("marks the owner's trades and average cost, over the chosen period", async ({ page, api }) => {
    const trade = { account_id: 1, instrument_id: 1, fees: "0", amount: null, unlock_date: null, note: null, quantity: "2", unit_price: "101" };
    api.override("GET", "/api/transactions", (route) => json(route, [
      { ...trade, id: 1, kind: "buy", date: "2026-07-01" }, { ...trade, id: 2, kind: "sell", date: "2026-11-20" },
    ]));
    await page.goto("/#/holding/1");
    const chart = page.locator(".price-panel");
    await expect(chart.locator(".marker-up title")).toHaveText(/^Achat du 1 juil\. 2026 : 2 à 101,00/);
    await expect(chart.locator(".marker-down")).toHaveCount(1);
    await expect(chart.locator(".chart-reference text").first()).toHaveText(/Prix de revient/);
    await chart.getByRole("button", { name: "1 mois" }).click();
    await expect(chart.locator(".marker-up")).toHaveCount(0);
    await expect(chart.locator(".marker-down")).toHaveCount(1);
  });

  test("a level far from the prices is written under the chart", async ({ page, api }) => {
    api.override("GET", "/api/holdings/1", (route) => json(route, { ...holdingDetail(1), rule: { target_weight_pct: null, buy_below: 10, sell_above: null, stop: null, note: null } }));
    await page.goto("/#/holding/1");
    await expect(page.locator(".price-panel").getByText(/Hors du graphique : .*Seuil d'achat 10,00/)).toBeVisible();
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
    await expect(page.locator(".price-panel .chart-reference text")).toHaveText([/Prix de revient/, "Seuil d'achat 115,00 €", "Objectif de vente 160,00 €"]);
  });

  test("labels FCPE value as an estimate and explains locked units", async ({ page }) => {
    await page.goto("/#/holding/3");
    await expect(page.getByText(/estimation au/)).toBeVisible();
    await expect(page.getByRole("region", { name: "Signal" }).getByText("Parts bloquées jusqu'au 1 juin 2029")).toBeVisible();
    await expect(page.getByText("Cours suivi : SOP.PA")).toBeVisible();
  });

  test("unknown holding links back to the placements", async ({ page }) => {
    await page.goto("/#/holding/999");
    await expect(page.getByRole("heading", { name: "Valeur inconnue" })).toBeVisible();
    await page.getByRole("link", { name: "Retour aux placements" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Placements" })).toBeVisible();
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/holding/1");
    await expect(page.getByRole("region", { name: "Signal" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});

test("holding page shows the AI explanation with its label", async ({ page }) => {
  await page.goto("/#/holding/1");
  const block = page.getByRole("region", { name: "Explication" });
  await expect(block.getByText("Texte généré par IA")).toBeVisible();
  await expect(block.getByText(/sous votre seuil d'achat de 115 €/)).toBeVisible();
});

test("holding page still shows the signal when the explanation is absent", async ({ page }) => {
  await page.goto("/#/holding/2");
  await expect(page.getByRole("region", { name: "Signal" }).getByText("Zone de vente")).toBeVisible();
  await expect(page.getByRole("region", { name: "Explication" }).getByText("Pas encore d'explication")).toBeVisible();
});

test("holding page lists its relevant news with safe links", async ({ page }) => {
  await page.goto("/#/holding/2");
  const list = page.getByRole("region", { name: "Actualités récentes" });
  await expect(list.getByText("Sopra Steria signe un contrat public")).toBeVisible();
  await expect(list.getByRole("link")).toHaveCount(0); // javascript: URLs are never rendered as links
});
