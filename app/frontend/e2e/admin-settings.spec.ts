import AxeBuilder from "@axe-core/playwright";

import { expect, expectNoHorizontalScroll, test } from "./fixtures";

const NEW_KEY = "sk-test-not-a-real-key-Wx42";

test("a saved AI key shows when it was set and its last characters, never its value", async ({ page }) => {
  await page.goto("/#/settings?partie=ia");
  const field = page.locator(".setting-field", { hasText: "Clé d'API OpenAI" });
  await expect(field.getByText("Enregistrée le 1 décembre 2026 · se termine par 7Qa9")).toBeVisible();
  await expect(field.locator("input")).toHaveCount(0);
  await field.getByRole("button", { name: "Remplacer" }).click();
  await expectNoHorizontalScroll(page);
});

test("replacing the AI key sends it once, on its own, and shows only its hint", async ({ page, api }) => {
  await page.goto("/#/settings?partie=ia");
  const field = page.locator(".setting-field", { hasText: "Clé d'API OpenAI" });
  await field.getByRole("button", { name: "Remplacer" }).click();
  await field.getByLabel("Clé d'API OpenAI").fill(NEW_KEY);
  await field.getByRole("button", { name: "Enregistrer la clé" }).click();

  await expect(field.getByText("Enregistrée le 19 décembre 2026 · se termine par Wx42")).toBeVisible();
  expect(api.calls).toContain("PUT /api/settings/OPENAI_API_KEY");
  expect(api.calls).not.toContain("PUT /api/settings");
  await expect(page.locator("body")).not.toContainText(NEW_KEY);
  // Saving a secret is not an unsaved change of the page.
  await expect(page.getByRole("region", { name: "Enregistrement des réglages" })).toHaveCount(0);
});

test("a stale TOTP check asks for a code, then saves the key", async ({ page, api }) => {
  let attempts = 0;
  api.override("PUT", "/api/settings/MISTRAL_API_KEY", (route) => {
    attempts += 1;
    const code = route.request().headers()["x-totp-code"];
    if (!code) return route.fulfill({ status: 403, json: { detail: { code: "totp_required", message: "Code requis." } } });
    return route.fulfill({ status: 204 });
  });
  await page.goto("/#/settings?partie=ia");
  await page.getByRole("button", { name: "Mistral", exact: true }).click();
  await page.getByLabel("Clé d'API Mistral").fill(NEW_KEY);
  await page.getByRole("button", { name: "Enregistrer la clé" }).click();

  const dialog = page.getByRole("dialog", { name: "Confirmer avec votre code" });
  await dialog.getByLabel("Code à 6 chiffres").fill("123456");
  await dialog.getByRole("button", { name: "Confirmer" }).click();
  await expect(dialog).toHaveCount(0);
  expect(attempts).toBe(2);
});

test("a key provided by the server is locked", async ({ page, api }) => {
  api.override("GET", "/api/settings", (route) => route.fulfill({ json: { settings: [
    { key: "LLM_PROVIDER", label: "Fournisseur", group: "Intelligence artificielle", kind: "choice", value: "openai", default: "openai", options: ["openai", "mistral", "ollama"], configured: true, restart_required: false, description: "" },
    { key: "OPENAI_API_KEY", label: "Clé d'API OpenAI", group: "Intelligence artificielle", kind: "secret", configured: true, set: true, set_at: null, hint: "Zz12", source: "file", restart_required: false, description: "", options: [], shown_when: { LLM_PROVIDER: "openai" } },
  ] } }));
  await page.goto("/#/settings?partie=ia");
  const field = page.locator(".setting-field", { hasText: "Clé d'API OpenAI" });
  await expect(field.getByText("Fournie par le serveur")).toBeVisible();
  await expect(field.getByRole("button")).toHaveCount(0);
});

test("deleting the AI key asks first", async ({ page, api }) => {
  await page.goto("/#/settings?partie=ia");
  const field = page.locator(".setting-field", { hasText: "Clé d'API OpenAI" });
  await field.getByRole("button", { name: "Supprimer" }).click();
  const dialog = page.getByRole("dialog", { name: "Supprimer la clé d'API OpenAI ?" });
  await dialog.getByRole("button", { name: "Supprimer" }).click();
  await expect(field.getByLabel("Clé d'API OpenAI")).toHaveAttribute("placeholder", "Collez la clé ici");
  expect(api.bodies["PUT /api/settings/OPENAI_API_KEY"] ?? [{ value: null }]).toContainEqual({ value: null });
});

test("Tester calls the provider through the API and reports success", async ({ page, api }) => {
  await page.goto("/#/settings?partie=ia");
  await page.getByRole("button", { name: "Tester la connexion" }).click();
  await expect(page.getByText("Le modèle a répondu : la connexion fonctionne.")).toBeVisible();
  expect(api.calls).toContain("POST /api/settings/test");
});

for (const theme of ["light", "dark"] as const) {
  test(`the administration settings pass axe in the ${theme} theme`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    await page.goto("/#/settings?partie=ia");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    await expect(page.getByText("se termine par 7Qa9")).toBeVisible();
    const results = await new AxeBuilder({ page }).include(".settings-page").analyze();
    const failures = results.violations.flatMap((violation) => violation.nodes.map((node) => `${violation.id} ${node.target.join(" ")}`));
    expect(failures).toEqual([]);
  });
}
