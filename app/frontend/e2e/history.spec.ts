import { expect, json, owner, test } from "./fixtures";

test.describe("Import history", () => {
  test("lists imports with their counts and issues", async ({ page }) => {
    await page.goto("/#/import");
    const history = page.getByRole("region", { name: "Historique" });
    const first = history.getByRole("row").filter({ hasText: "transactions.csv" });
    await expect(first).toContainText("Trade Republic");
    await expect(first).toContainText("Importé");
    await expect(first.getByRole("cell").nth(6)).toHaveText("4");
    await expect(history.getByRole("row").filter({ hasText: "operations.xlsx" })).toContainText("Refusé");

    await first.getByRole("button", { name: "Détails" }).click();
    const detail = page.getByRole("region", { name: "Import n° 12" });
    await expect(detail).toContainText("Ligne 11 : type d'opération inconnu");
    await expect(detail).toContainText("Ligne 12 : livraison de titres sans contrepartie");
  });

  test("Annuler l'import shows why it is blocked", async ({ page, api }) => {
    api.override("POST", "/api/imports/12/revert", (route) => json(route, { detail: {
      code: "revert_blocked", row_number: null,
      blocking: [{ transaction_id: 40, account_id: 1, date: "2026-09-01", kind: "sell", import_batch_id: null }],
    } }, 409));
    await page.goto("/#/import");
    await page.getByRole("row").filter({ hasText: "transactions.csv" }).getByRole("button", { name: "Détails" }).click();
    await page.getByRole("button", { name: "Annuler l'import" }).click();
    const dialog = page.getByRole("dialog", { name: "Annuler cet import ?" });
    await expect(dialog).toContainText("Les 4 lignes créées par l'import n° 12 seront retirées");
    await dialog.getByRole("button", { name: "Annuler l'import" }).click();
    await expect(page.getByRole("alert")).toContainText("la vente du 1 sept. 2026 (saisie manuelle) utilise des titres");
    await expect(page.getByRole("alert")).toContainText("Rien n'a été modifié");
  });

  test("reverting asks for a fresh code, then reloads the history", async ({ page, api }) => {
    let attempts = 0;
    api.override("POST", "/api/imports/12/revert", (route) => {
      attempts += 1;
      if (attempts === 1) return json(route, { detail: { code: "totp_required", message: "Confirmez avec un code." } }, 403);
      expect(route.request().headers()["x-totp-code"]).toBe("123456");
      return route.fulfill({ status: 204 });
    });
    await page.goto("/#/import");
    await page.getByRole("row").filter({ hasText: "transactions.csv" }).getByRole("button", { name: "Détails" }).click();
    await page.getByRole("button", { name: "Annuler l'import" }).click();
    await page.getByRole("dialog", { name: "Annuler cet import ?" }).getByRole("button", { name: "Annuler l'import" }).click();
    const prompt = page.getByRole("dialog", { name: "Confirmer avec votre code" });
    await prompt.getByLabel("Code à 6 chiffres").fill("123456");
    await prompt.getByRole("button", { name: "Confirmer" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Import n° 12 annulé" })).toBeVisible();
    await expect.poll(() => api.calls.filter((call) => call === "GET /api/imports").length).toBeGreaterThan(1);
  });

  test("a viewer sees the history without the revert button", async ({ page, api }) => {
    api.override("GET", "/api/auth/me", (route) => json(route, { ...owner, role: "viewer" }));
    await page.goto("/#/import");
    await page.getByRole("row").filter({ hasText: "transactions.csv" }).getByRole("button", { name: "Détails" }).click();
    await expect(page.getByRole("region", { name: "Import n° 12" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Annuler l'import" })).toHaveCount(0);
  });
});

test.describe("Run history", () => {
  test("Journal des exécutions expands a failed bank sync", async ({ page }) => {
    await page.goto("/#/settings?partie=donnees");
    const panel = page.locator("section[aria-labelledby='runs-title']");
    await expect(panel.getByRole("heading", { name: "Journal des exécutions" })).toBeVisible();
    const failed = panel.getByRole("row").filter({ hasText: "Partielle" });
    await expect(failed).toContainText("Planifiée");
    await expect(failed).toContainText("Banques");
    await failed.getByRole("button", { name: "Détails" }).click();
    const detail = panel.getByRole("region");
    await expect(detail).toContainText("BNP Paribas");
    await expect(detail).toContainText("Accord expiré");
    await expect(detail).toContainText("reliez à nouveau la banque depuis Comptes");
    await expect(detail).toContainText("Nettoyage de l'historique");
  });
});
