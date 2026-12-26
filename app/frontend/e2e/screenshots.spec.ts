import { expect, test } from "./fixtures";

// Visual review aid, not an assertion suite: SCREENSHOTS=1 npx playwright test screenshots
test.skip(!process.env.SCREENSHOTS, "set SCREENSHOTS=1 to capture review screenshots");

const views = [
  { name: "portfolio", hash: "#/portfolio", ready: "Positions" },
  { name: "home", hash: "#/", ready: "Patrimoine net" },
  { name: "transactions", hash: "#/transactions", ready: "Historique" },
];

for (const theme of ["light", "dark"]) {
  for (const view of views) {
    test(`${view.name} ${theme}`, async ({ page }, testInfo) => {
      await page.addInitScript((value) => localStorage.setItem("mpp-theme", value), theme);
      await page.goto(`/${view.hash}`);
      await expect(page.getByRole("region", { name: view.ready })).toBeVisible();
      await page.waitForTimeout(300);
      await page.screenshot({ path: `screenshots/${testInfo.project.name}-${view.name}-${theme}.png`, fullPage: true });
    });
  }
}
