import { expect, owner, test, users } from "./fixtures";

test.describe("Utilisateurs", () => {
  test("an admin invites Camille as Lecture seule and sees the link once", async ({ page, api }) => {
    api.override("POST", "/api/users", (route) => route.fulfill({ status: 201, json: {
      user: { ...users[1], id: 3, username: "camille", display_name: "Camille", role: "viewer", totp_enrolled: false },
      invitation_token: "tok-xyz" } }));
    await page.goto("/#/settings?partie=utilisateurs");
    const section = page.getByRole("region", { name: "Utilisateurs" });
    await section.getByRole("button", { name: "Inviter" }).click();
    await section.getByLabel("Identifiant").fill("camille");
    await section.getByLabel("Nom affiché").fill("Camille");
    await section.getByLabel("Rôle", { exact: true }).selectOption({ label: "Lecture seule" });
    await section.getByRole("button", { name: "Créer l'invitation" }).click();
    const link = section.getByLabel("Lien d'invitation");
    await expect(link).toHaveValue(/#\/invitation\/tok-xyz$/);
    expect(api.bodies["POST /api/users"]).toEqual([{ username: "camille", display_name: "Camille", role: "viewer" }]);
    await section.getByRole("button", { name: "J'ai copié le lien" }).click();
    await expect(link).toHaveCount(0);
  });

  test("disabling a user asks for confirmation", async ({ page, api }) => {
    api.override("PATCH", "/api/users/2", (route) => route.fulfill({ json: { ...users[1], disabled: true } }));
    await page.goto("/#/settings?partie=utilisateurs");
    const section = page.getByRole("region", { name: "Utilisateurs" });
    await section.getByRole("row", { name: /Bob/ }).getByRole("button", { name: "Désactiver" }).click();
    const dialog = page.getByRole("dialog", { name: "Désactiver Bob ?" });
    await expect(dialog).toBeVisible();
    expect(api.calls.filter((call) => call.startsWith("PATCH"))).toEqual([]);
    await dialog.getByRole("button", { name: "Désactiver" }).click();
    await expect(dialog).toHaveCount(0);
    expect(api.bodies["PATCH /api/users/2"]).toEqual([{ disabled: true }]);
  });

  test("a sensitive action asks for a fresh code when the server wants one", async ({ page, api }) => {
    let attempts = 0;
    api.override("PATCH", "/api/users/2", (route) => {
      attempts += 1;
      if (!route.request().headers()["x-totp-code"]) {
        return route.fulfill({ status: 403, json: { detail: { code: "totp_required", message: "Confirmez avec un code." } } });
      }
      return route.fulfill({ json: { ...users[1], role: "viewer" } });
    });
    await page.goto("/#/settings?partie=utilisateurs");
    const section = page.getByRole("region", { name: "Utilisateurs" });
    await section.getByRole("row", { name: /Bob/ }).getByLabel("Rôle de Bob").selectOption({ label: "Lecture seule" });
    const prompt = page.getByRole("dialog", { name: "Confirmer avec votre code" });
    await prompt.getByLabel("Code à 6 chiffres").fill("654321");
    await prompt.getByRole("button", { name: "Confirmer" }).click();
    await expect(prompt).toHaveCount(0);
    expect(attempts).toBe(2);
  });

  test("a viewer sees no Utilisateurs section and no edit buttons", async ({ page, api }) => {
    api.override("GET", "/api/auth/me", (route) => route.fulfill({ json: { ...owner, id: 3, username: "camille", role: "viewer" } }));
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Votre patrimoine");
    await expect(page.getByRole("button", { name: "Ajouter", exact: true })).toHaveCount(0);
    await page.goto("/#/portfolio");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Placements");
    await expect(page.getByRole("button", { name: "Régénérer les analyses IA" })).toHaveCount(0);
    await page.goto("/#/settings?partie=utilisateurs");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Réglages");
    await expect(page.getByRole("region", { name: "Utilisateurs" })).toHaveCount(0);
    await expect(page.getByRole("region", { name: "Apparence" })).toBeVisible();
    expect(api.calls).not.toContain("GET /api/settings");
  });

  test("sessions and devices can be revoked", async ({ page, api }) => {
    await page.goto("/#/settings?partie=compte");
    const security = page.getByRole("region", { name: "Sécurité" });
    await expect(security.getByText("Firefox")).toBeVisible();
    await security.getByRole("row", { name: /Pixel 9/ }).getByRole("button", { name: "Révoquer" }).click();
    await page.getByRole("dialog", { name: "Révoquer Pixel 9 ?" }).getByRole("button", { name: "Révoquer" }).click();
    await expect.poll(() => api.calls).toContain("DELETE /api/auth/devices/5");
  });
});
