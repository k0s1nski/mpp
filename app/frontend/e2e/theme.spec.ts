import AxeBuilder from "@axe-core/playwright";

import { expect, test } from "./fixtures";

test.describe("Océan theme", () => {
  test("follows the system colour scheme while the choice is Système", async ({ page }) => {
    await page.emulateMedia({ colorScheme: "dark" });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.emulateMedia({ colorScheme: "light" });
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  });

  test("choosing Sombre in Réglages persists after reload", async ({ page, api }) => {
    await page.emulateMedia({ colorScheme: "light" });
    await page.goto("/#/settings");
    const appearance = page.getByRole("group", { name: "Apparence" });
    await appearance.getByRole("radio", { name: "Sombre" }).check();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect.poll(() => api.bodies["PATCH /api/auth/me"]).toEqual([{ theme: "dark" }]);
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.getByRole("group", { name: "Apparence" }).getByRole("radio", { name: "Sombre" })).toBeChecked();
  });

  test("uses Bricolage Grotesque", async ({ page }) => {
    await page.goto("/");
    const family = await page.evaluate(() => getComputedStyle(document.body).fontFamily);
    expect(family).toContain("Bricolage Grotesque");
  });

  for (const scheme of ["light", "dark"] as const) {
    test(`text contrast passes on Accueil in ${scheme}`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await expect(page.locator("html")).toHaveAttribute("data-theme", scheme);
      const results = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
      const failures = results.violations.flatMap((violation) => violation.nodes.map((node) => `${node.target.join(" ")}: ${node.failureSummary}`));
      expect(failures).toEqual([]);
    });
  }
});
