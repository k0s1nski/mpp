import { expect, test } from "./fixtures";

test("selecting Mistral shows its model and API-key settings", async ({ page }) => {
  await page.goto("/#/settings?partie=ia");
  await page.getByRole("button", { name: "Mistral", exact: true }).click();

  await expect(page.getByLabel("Modèle Mistral")).toHaveValue("mistral-small-latest");
  await expect(page.getByLabel("Clé d'API Mistral")).toBeVisible();
  await expect(page.getByLabel("Modèle OpenAI")).toHaveCount(0);
});

test("each usage can name its own model, and an empty one means the provider's", async ({ page, api }) => {
  api.override("PUT", "/api/settings", (route) => route.fulfill({ json: { settings: [] } }));
  await page.goto("/#/settings?partie=ia");
  const model = page.getByLabel("Modèle de l'assistant");
  await expect(model).toHaveValue("");
  await expect(page.getByRole("heading", { name: "Assistant", level: 2 })).toBeVisible();
  await expect(page.getByLabel("Conservation des conversations")).toHaveValue("30");

  await model.fill("gpt-4.1");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect.poll(() => api.bodies["PUT /api/settings"]).toEqual([{ values: { LLM_MODEL_ASSISTANT: "gpt-4.1" } }]);
});

test("clearing a usage's model is allowed", async ({ page }) => {
  await page.goto("/#/settings?partie=ia");
  const model = page.getByLabel("Modèle de l'assistant");
  await model.fill("x");
  await model.fill("");
  await expect(page.getByText("Ce champ est obligatoire.")).toHaveCount(0);
});

test("Réglages are split into parts, each with its own address", async ({ page }) => {
  await page.goto("/#/settings");
  const parts = page.getByRole("navigation", { name: "Parties des réglages" });
  await expect(parts.getByRole("link", { name: "Compte" })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { name: "Sécurité" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Regroupements" })).toHaveCount(0);
  await parts.getByRole("link", { name: "Données" }).click();
  await expect(page).toHaveURL(/partie=donnees/);
  await expect(page.getByRole("heading", { name: "Regroupements" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Journal des exécutions" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Sécurité" })).toHaveCount(0);
});

test("a change is kept from one part to another, and saving opens the part to correct", async ({ page, api }) => {
  await page.goto("/#/settings?partie=ia");
  const days = page.getByLabel("Conservation des conversations");
  await days.fill("beaucoup");
  const parts = page.getByRole("navigation", { name: "Parties des réglages" });
  await parts.getByRole("link", { name: "Compte" }).click();
  await expect(page.getByText("1 modification non enregistrée")).toBeVisible();
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect(page).toHaveURL(/partie=ia/);
  await expect(days).toHaveValue("beaucoup");
  await expect(days).toHaveAttribute("aria-invalid", "true");
  expect(api.calls).not.toContain("PUT /api/settings");
});
