import { expect, test } from "./fixtures";

const pages = [
  { hash: "#/", heading: "Your portfolio", tab: "Portfolio" },
  { hash: "#/news", heading: "News", tab: "News" },
  { hash: "#/data", heading: "Data", tab: "Data" },
  { hash: "#/settings", heading: "Settings", tab: "Settings" },
];

test.describe("Navigation", () => {
  for (const target of pages) {
    test(`${target.tab} tab opens its page with one main heading`, async ({ page }) => {
      await page.goto("/");
      await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: target.tab, exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`${target.hash.replace("/", "\\/")}$`));
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(target.heading);
      await expect(page.getByRole("link", { name: target.tab, exact: true })).toHaveAttribute("aria-current", "page");
    });
  }

  test("holding pages keep the Portfolio tab active", async ({ page }) => {
    await page.goto("/#/holding/2");
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Portfolio" })).toHaveAttribute("aria-current", "page");
  });

  test("keyboard users reach the main actions in order", async ({ page, isMobile }) => {
    test.skip(isMobile, "no hardware keyboard on mobile");
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const order = ["Mon Pti’Pécule", "Portfolio", "News", "Data", "Settings", "Switch to dark theme", "Add purchase"];
    for (const name of order) {
      await page.keyboard.press("Tab");
      await expect(page.locator(":focus")).toHaveAccessibleName(name);
    }
  });
});
