import { expect, expectNoHorizontalScroll, test } from "./fixtures";

const pages = [
  { hash: "#/", heading: "Votre patrimoine", tab: "Accueil" },
  { hash: "#/accounts", heading: "Comptes", tab: "Comptes" },
  { hash: "#/cashflow", heading: "Budget", tab: "Budget" },
  { hash: "#/portfolio", heading: "Placements", tab: "Placements" },
  { hash: "#/report", heading: /2026/, tab: "Bilan" },
];
const placements = [
  { hash: "#/transactions", heading: "Opérations" },
  { hash: "#/income", heading: "Revenus et frais" },
  { hash: "#/news", heading: "Actualités" },
];
const tools = [
  { hash: "#/assistant", heading: "Assistant" },
  { hash: "#/settings", heading: "Réglages" },
];

test.describe("Navigation", () => {
  for (const target of pages) {
    test(`${target.tab} tab opens its page with one main heading`, async ({ page }) => {
      await page.goto(target.tab === "Accueil" ? "/#/accounts" : "/");
      await page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: target.tab, exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`${target.hash.replace("/", "\\/")}$`));
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(target.heading);
      await expect(page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: target.tab, exact: true })).toHaveAttribute("aria-current", "page");
    });
  }

  for (const target of placements) {
    test(`${target.heading} is a section of Placements`, async ({ page }) => {
      await page.goto("/#/portfolio");
      const sections = page.getByRole("navigation", { name: "Placements" });
      await sections.getByRole("link", { name: target.heading }).click();
      await expect(page).toHaveURL(new RegExp(`${target.hash.replace("/", "\\/")}$`));
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(target.heading);
      await expect(sections.getByRole("link", { name: target.heading })).toHaveAttribute("aria-current", "page");
      await expect(page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: "Placements" })).toHaveAttribute("aria-current", "page");
    });
  }

  for (const target of tools) {
    test(`${target.heading} opens from the top bar`, async ({ page }) => {
      await page.goto("/");
      const link = page.getByRole("banner").getByRole("link", { name: target.heading });
      await link.click();
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(target.heading);
      await expect(link).toHaveAttribute("aria-current", "page");
    });
  }

  test("Ajouter offers an operation, an account and an import", async ({ page }) => {
    await page.goto("/#/accounts");
    const button = page.getByRole("button", { name: "Ajouter", exact: true });
    await button.click();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("link", { name: "Un compte" })).toHaveCount(0);
    await expect(button).toBeFocused();
    await button.click();
    await page.getByRole("heading", { level: 1 }).click({ position: { x: 5, y: 5 } });
    await expect(button).toHaveAttribute("aria-expanded", "false");

    await button.click();
    await page.getByRole("button", { name: "Une opération" }).click();
    await expect(page.getByRole("dialog", { name: "Nouvelle opération" })).toBeVisible();
    await page.keyboard.press("Escape");
    await button.click();
    await page.getByRole("link", { name: "Un compte" }).click();
    await expect(page.getByRole("dialog", { name: "Ajouter un compte" })).toBeVisible();
    await expect(page).toHaveURL(/#\/accounts$/);
    await page.getByRole("button", { name: "Fermer" }).click();
    await button.click();
    await page.getByRole("link", { name: "Un relevé à importer" }).click();
    await expect(page).toHaveURL(/#\/import$/);
    await expect(page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: "Comptes" })).toHaveAttribute("aria-current", "page");
  });

  test("the five entries fit on a phone without scrolling", async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.goto("/");
    const nav = page.getByRole("navigation", { name: "Principale" });
    await expect(nav.getByRole("link")).toHaveCount(5);
    expect(await nav.evaluate((element) => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0);
    await expectNoHorizontalScroll(page);
  });

  test("holding pages keep the Placements tab active", async ({ page }) => {
    await page.goto("/#/holding/2");
    await expect(page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: "Placements" })).toHaveAttribute("aria-current", "page");
  });

  test("keyboard users reach the main actions in order", async ({ page, isMobile }) => {
    test.skip(isMobile, "no hardware keyboard on mobile");
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const order = ["Mon Pti’Pécule", "Accueil", "Comptes", "Budget", "Placements", "Bilan", "Assistant", "Réglages", "Passer au thème sombre", "Ajouter"];
    for (const name of order) {
      await page.keyboard.press("Tab");
      await expect(page.locator(":focus")).toHaveAccessibleName(name);
    }
  });
});
