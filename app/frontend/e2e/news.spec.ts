import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test.describe("Actualités", () => {
  test("lists relevant news, newest first", async ({ page }) => {
    await page.goto("/#/news");
    await expect(page.getByRole("heading", { level: 1, name: "Actualités" })).toBeVisible();
    const items = page.getByRole("region", { name: "Articles" }).getByRole("listitem");
    await expect(items).toHaveCount(2);
    await expect(items.nth(0)).toContainText("Airbus relève son objectif de livraisons");
    await expect(items.nth(0).getByRole("link")).toHaveAttribute("href", "https://news.example/airbus");
    await expect(items.nth(0).getByRole("link")).toHaveAttribute("rel", /noopener/);
  });

  test("news page filters by holding", async ({ page, api }) => {
    await page.goto("/#/news");
    await page.getByLabel("Valeur").selectOption("3");
    const items = page.getByRole("region", { name: "Articles" }).getByRole("listitem");
    await expect(items).toHaveCount(1);
    await expect(items.nth(0)).toContainText("Sopra Steria");
    expect(api.calls).toContain("GET /api/news?instrument_id=3");
  });

  test("articles are gathered by holding until one is chosen", async ({ page }) => {
    await page.goto("/#/news");
    const articles = page.getByRole("region", { name: "Articles" });
    await expect(articles.getByRole("heading", { level: 3 })).toHaveCount(2);
    await expect(page.getByText("du plus récent au plus ancien")).toBeVisible();
    await page.getByLabel("Valeur").selectOption("3");
    await expect(articles.getByRole("heading", { level: 3 })).toHaveCount(0);
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/news");
    await expect(page.getByRole("region", { name: "Articles" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});

test("portfolio shows the weekly digest", async ({ page }) => {
  await page.goto("/#/portfolio");
  const digest = page.getByRole("region", { name: "Résumé de la semaine" });
  await expect(digest.getByText(/Airbus passe en zone d'achat/)).toBeVisible();
  await expect(digest.getByText("Texte généré par IA")).toBeVisible();
});
