import { expect, test } from "./fixtures";

test("selecting Mistral shows its model and API-key settings", async ({ page }) => {
  await page.goto("/#/settings");
  await page.getByRole("button", { name: "Mistral", exact: true }).click();

  await expect(page.getByLabel("Modèle Mistral")).toHaveValue("mistral-small-latest");
  await expect(page.getByLabel("Clé d'API Mistral")).toBeVisible();
  await expect(page.getByLabel("Modèle OpenAI")).toHaveCount(0);
});
