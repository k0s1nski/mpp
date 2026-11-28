import { expect, test } from "./fixtures";

// Visual review aid, not an assertion suite: SCREENSHOTS=1 npx playwright test screenshots
test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to capture review screenshots");

const views = [
  { name: "portfolio", hash: "#/", ready: "Holdings" },
  { name: "holding", hash: "#/holding/1", ready: "Purchases" },
  { name: "news", hash: "#/news", ready: "Your holdings" },
  { name: "data", hash: "#/data", ready: "Stock update" },
];

for (const theme of ["light", "dark"]) {
  for (const view of views) {
    test(`${view.name} ${theme}`, async ({ page }, testInfo) => {
      await page.addInitScript((value) => localStorage.setItem("portfolio-theme", value), theme);
      await page.goto(`/${view.hash}`);
      await expect(page.getByRole("region", { name: view.ready })).toBeVisible();
      await page.waitForTimeout(300);
      await page.screenshot({ path: `screenshots/${testInfo.project.name}-${view.name}-${theme}.png`, fullPage: true });
    });
  }
}
