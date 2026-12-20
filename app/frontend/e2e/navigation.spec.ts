import { expect, test } from "./fixtures";

const pages = [
  { hash: "#/", heading: "Votre portefeuille", tab: "Portefeuille" },
  { hash: "#/transactions", heading: "Opérations", tab: "Opérations" },
  { hash: "#/news", heading: "Actualités", tab: "Actualités" },
  { hash: "#/income", heading: "Revenus et frais", tab: "Revenus et frais" },
  { hash: "#/assistant", heading: "Assistant", tab: "Assistant" },
  { hash: "#/settings", heading: "Réglages", tab: "Réglages" },
];

test.describe("Navigation", () => {
  for (const target of pages) {
    test(`${target.tab} tab opens its page with one main heading`, async ({ page }) => {
      await page.goto("/#/transactions");
      await page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: target.tab, exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`${target.hash.replace("/", "\\/")}$`));
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(target.heading);
      await expect(page.getByRole("link", { name: target.tab, exact: true })).toHaveAttribute("aria-current", "page");
    });
  }

  test("holding pages keep the Portefeuille tab active", async ({ page }) => {
    await page.goto("/#/holding/2");
    await expect(page.getByRole("navigation", { name: "Principale" }).getByRole("link", { name: "Portefeuille" })).toHaveAttribute("aria-current", "page");
  });

  test("keyboard users reach the main actions in order", async ({ page, isMobile }) => {
    test.skip(isMobile, "no hardware keyboard on mobile");
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const order = ["Mon Pti’Pécule", "Portefeuille", "Assistant", "Comptes", "Mouvements", "Revenus et frais", "Bilan", "Opérations", "Importer", "Actualités", "Réglages", "Passer au thème sombre", "Ajouter une opération"];
    for (const name of order) {
      await page.keyboard.press("Tab");
      await expect(page.locator(":focus")).toHaveAccessibleName(name);
    }
  });
});
