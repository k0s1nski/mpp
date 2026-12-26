import { expect, expectNoHorizontalScroll, json, portfolio, test } from "./fixtures";

test.describe("Placements", () => {
  test("shows totals with the incomplete badge when a position has no price", async ({ page }) => {
    await page.goto("/#/portfolio");
    await expect(page.getByRole("heading", { level: 1, name: "Placements" })).toBeVisible();
    const summary = page.getByRole("region", { name: "Résumé du portefeuille" });
    await expect(summary.getByText("3 900,00 €")).toBeVisible();
    await expect(summary.getByText("Incomplet")).toBeVisible();
    await expect(summary.getByText("+400,00 €")).toBeVisible();
  });

  test("shows one card per account with cash when deposits exist", async ({ page }) => {
    await page.goto("/#/portfolio");
    const accounts = page.getByRole("region", { name: "Comptes" });
    const cto = accounts.getByRole("article", { name: "Trade Republic" });
    await expect(cto.getByText("2 100,00 €")).toBeVisible();
    await expect(cto.getByText("Liquidités")).toBeVisible();
    await expect(cto.getByText("250,00 €")).toBeVisible();
    await expect(accounts.getByRole("article", { name: "Amundi PEE" }).getByText("Liquidités")).toHaveCount(0);
  });

  test("shows combined Sopra Steria exposure", async ({ page }) => {
    await page.goto("/#/portfolio");
    const sopra = page.getByRole("region", { name: "Exposition" }).getByRole("listitem").filter({ hasText: "Sopra Steria Group" });
    await expect(sopra.getByText("71,8 %")).toBeVisible();
    await expect(sopra.getByText(/au-dessus de 15 %/)).toBeVisible();
  });

  test("shows returns against the CAC 40", async ({ page }) => {
    await page.goto("/#/portfolio");
    const returns = page.getByRole("region", { name: "Performance" });
    await expect(returns.getByText("+8,4 %")).toBeVisible();
    await expect(returns.getByText("+6,1 %")).toBeVisible();
    await expect(returns.getByText("+3,2 %")).toBeVisible();
    await expect(page.getByRole("img", { name: /Valeur du portefeuille/ })).toBeVisible();
  });

  test("lists holdings, labels the fund estimate and the missing price", async ({ page }) => {
    await page.goto("/#/portfolio");
    const holdings = page.getByRole("region", { name: "Positions", exact: true });
    await expect(holdings.getByRole("row")).toHaveCount(5); // header + 4 positions
    await expect(holdings.getByText("estimation")).toBeVisible();
    await expect(holdings.getByText("Pas encore de cours")).toBeVisible();
  });

  test("selecting a row opens the holding", async ({ page }) => {
    await page.goto("/#/portfolio");
    await page.getByRole("region", { name: "Positions", exact: true }).getByRole("link", { name: /AIR\.PA/ }).click();
    await expect(page).toHaveURL(/#\/holding\/1$/);
    await expect(page.getByRole("heading", { level: 1, name: "Airbus SE" })).toBeVisible();
  });

  test("empty portfolio invites the first transaction", async ({ page, api }) => {
    api.override("GET", "/api/portfolio", (route) => json(route, { ...portfolio, positions: [], accounts: [], exposure: [],
      totals: { value: "0.00", invested: "0.00", unrealised: "0.00", realised: "0.00", dividends: "0.00", incomplete: false } }));
    api.override("GET", "/api/portfolio/performance", (route) => json(route, { start: null, series: [], xirr: null, twr: null, benchmark: { symbol: "^FCHI", return: null } }));
    await page.goto("/#/portfolio");
    await expect(page.getByRole("heading", { name: "Aucune position" })).toBeVisible();
    await page.getByRole("button", { name: "Saisir une première opération" }).click();
    await expect(page.getByRole("dialog", { name: "Nouvelle opération" })).toBeVisible();
  });

  test("reports an unreachable backend", async ({ page, api }) => {
    api.override("GET", "/api/portfolio", (route) => route.abort("connectionrefused"));
    await page.goto("/#/portfolio");
    await expect(page.getByRole("alert")).toContainText("injoignable");
  });

  test("theme choice persists across reloads", async ({ page }) => {
    await page.goto("/#/portfolio");
    await page.getByRole("button", { name: "Passer au thème sombre" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.reload();
    await expect(page.getByRole("button", { name: "Passer au thème clair" })).toBeVisible();
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/portfolio");
    await expect(page.getByRole("region", { name: "Positions", exact: true })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });

  test("the positions table shows every column on a laptop", async ({ page, isMobile }) => {
    test.skip(isMobile, "the table scrolls on a phone");
    await page.setViewportSize({ width: 1360, height: 850 });
    await page.goto("/#/portfolio");
    const scroll = page.getByRole("region", { name: "Positions", exact: true }).locator(".table-scroll");
    await expect(scroll).toBeVisible();
    expect(await scroll.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0);
  });
});

test("lists buy-zone holdings first with their top reason", async ({ page }) => {
  await page.goto("/#/portfolio");
  const items = page.getByRole("region", { name: "Signaux" }).getByRole("listitem");
  await expect(items).toHaveCount(3);
  await expect(items.nth(0)).toContainText("AIR.PA");
  await expect(items.nth(0)).toContainText("Zone d'achat");
  await expect(items.nth(0)).toContainText("Sous votre seuil d'achat de 115 €");
  await expect(items.nth(1)).toContainText("Zone de vente");
  await expect(items.nth(2)).toContainText("Rien à faire");
});

test("flags returns that leave out a holding without a price", async ({ page, api }) => {
  api.override("GET", "/api/portfolio/performance", (route) => json(route, { start: "2026-07-01", series: [], xirr: 0.1, twr: 0.1, incomplete: true, benchmark: { symbol: "^FCHI", return: 0.02 } }));
  await page.goto("/#/portfolio");
  await expect(page.getByRole("region", { name: "Performance" }).getByText(/hors positions sans cours/)).toBeVisible();
});

test("shows fractional quantities to six decimals", async ({ page, api }) => {
  api.override("GET", "/api/portfolio", (route) => json(route, { ...portfolio, positions: [{ ...portfolio.positions[0], quantity: "3.123456" }] }));
  await page.goto("/#/portfolio");
  await expect(page.getByRole("region", { name: "Positions", exact: true }).getByText("3,123456")).toBeVisible();
});
