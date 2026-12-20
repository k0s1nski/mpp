import { expect, test } from "./fixtures";

test("selecting Mistral shows its model and API-key settings", async ({ page }) => {
  await page.goto("/#/settings");
  await page.getByRole("button", { name: "Mistral", exact: true }).click();

  await expect(page.getByLabel("Modèle Mistral")).toHaveValue("mistral-small-latest");
  await expect(page.getByLabel("Clé d'API Mistral")).toBeVisible();
  await expect(page.getByLabel("Modèle OpenAI")).toHaveCount(0);
});

test("each usage can name its own model, and an empty one means the provider's", async ({ page, api }) => {
  api.override("PUT", "/api/settings", (route) => route.fulfill({ json: { settings: [] } }));
  await page.goto("/#/settings");
  const model = page.getByLabel("Modèle de l'assistant");
  await expect(model).toHaveValue("");
  await expect(page.getByRole("heading", { name: "Assistant", level: 2 })).toBeVisible();
  await expect(page.getByLabel("Conservation des conversations")).toHaveValue("30");

  await model.fill("gpt-4.1");
  await page.getByRole("button", { name: "Enregistrer", exact: true }).click();
  await expect.poll(() => api.bodies["PUT /api/settings"]).toEqual([{ values: { LLM_MODEL_ASSISTANT: "gpt-4.1" } }]);
});

test("clearing a usage's model is allowed", async ({ page }) => {
  await page.goto("/#/settings");
  const model = page.getByLabel("Modèle de l'assistant");
  await model.fill("x");
  await model.fill("");
  await expect(page.getByText("Ce champ est obligatoire.")).toHaveCount(0);
});
