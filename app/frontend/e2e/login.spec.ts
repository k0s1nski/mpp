import AxeBuilder from "@axe-core/playwright";

import { expect, owner, test } from "./fixtures";

const unauthenticated = { detail: { code: "unauthenticated", message: "Connexion requise." } };

test.describe("Connexion", () => {
  test.beforeEach(async ({ api }) => {
    let signedIn = false;
    api.override("GET", "/api/auth/me", (route) => signedIn
      ? route.fulfill({ json: owner })
      : route.fulfill({ status: 401, json: unauthenticated }));
    api.override("POST", "/api/auth/login", async (route) => {
      const body = route.request().postDataJSON();
      if (body.username === "locked") {
        return route.fulfill({ status: 429, json: { detail: { code: "locked", message: "Trop d'essais : réessayez dans 15 minutes." } } });
      }
      if (body.code !== "123456") {
        return route.fulfill({ status: 401, json: { detail: { code: "invalid", message: "Identifiant, mot de passe ou code incorrect." } } });
      }
      signedIn = true;
      return route.fulfill({ json: owner });
    });
  });

  async function fill(page, username: string, code: string) {
    await page.getByLabel("Identifiant").fill(username);
    await page.getByLabel("Mot de passe").fill("correct horse battery");
    await page.getByLabel("Code à 6 chiffres").fill(code);
    await page.getByRole("button", { name: "Se connecter" }).click();
  }

  test("an unauthenticated visit shows the login screen", async ({ page }) => {
    await page.goto("/#/transactions");
    await expect(page.getByRole("heading", { level: 1, name: "Connexion" })).toBeVisible();
    await expect(page.getByRole("navigation", { name: "Principale" })).toHaveCount(0);
  });

  test("a wrong code says so and keeps the fields", async ({ page }) => {
    await page.goto("/");
    await fill(page, "owner", "000000");
    await expect(page.getByRole("alert")).toContainText("code incorrect");
    await expect(page.getByLabel("Identifiant")).toHaveValue("owner");
    await expect(page.getByLabel("Code à 6 chiffres")).toHaveValue("");
  });

  test("a locked account says when to retry", async ({ page }) => {
    await page.goto("/");
    await fill(page, "locked", "123456");
    await expect(page.getByRole("alert")).toHaveText("Compte verrouillé, réessayez dans 15 minutes.");
  });

  test("success lands on Accueil", async ({ page }) => {
    await page.goto("/");
    await fill(page, "owner", "123456");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Votre portefeuille");
    await expect(page).toHaveURL(/#\/$/);
  });

  test("an invitation sets the password, shows the QR code and the recovery codes once", async ({ page, api }) => {
    api.override("POST", "/api/auth/invitations/tok-123", (route) => route.fulfill({ json: {
      otpauth_uri: "otpauth://totp/Mon%20Pti%27P%C3%A9cule:camille?secret=JBSWY3DPEHPK3PXP&issuer=Mon%20Pti%27P%C3%A9cule" } }));
    api.override("POST", "/api/auth/totp/confirm", (route) => route.fulfill({ json: {
      recovery_codes: Array.from({ length: 10 }, (_, index) => `code${index}-abcde`) } }));
    await page.goto("/#/invitation/tok-123");
    await expect(page.getByRole("heading", { level: 1, name: "Bienvenue" })).toBeVisible();
    await page.getByLabel("Nouveau mot de passe").fill("a long enough password");
    await page.getByLabel("Confirmer le mot de passe").fill("a long enough password");
    await page.getByRole("button", { name: "Continuer" }).click();
    await expect(page.getByRole("img", { name: "QR code à scanner" })).toBeVisible();
    await expect(page.getByText("JBSWY3DPEHPK3PXP")).toBeVisible();
    await page.getByLabel("Code à 6 chiffres").fill("123456");
    await page.getByRole("button", { name: "Valider" }).click();
    await expect(page.getByRole("list", { name: "Codes de secours" }).getByRole("listitem")).toHaveCount(10);
    expect(api.bodies["POST /api/auth/totp/confirm"]).toEqual([{ username: "camille", password: "a long enough password", code: "123456" }]);
  });

  test("first start creates the owner, links the authenticator app, then shows the login", async ({ page, api }) => {
    let created = false;
    api.override("GET", "/api/auth/setup", (route) => route.fulfill({ json: { needed: !created } }));
    api.override("POST", "/api/auth/setup", (route) => {
      created = true;
      return route.fulfill({ status: 201, json: {
        otpauth_uri: "otpauth://totp/Mon%20Pti%27P%C3%A9cule:anthony?secret=JBSWY3DPEHPK3PXP&issuer=Mon%20Pti%27P%C3%A9cule" } });
    });
    api.override("POST", "/api/auth/totp/confirm", (route) => route.fulfill({ json: {
      recovery_codes: Array.from({ length: 10 }, (_, index) => `code${index}-abcde`) } }));
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: "Premier lancement" })).toBeVisible();
    await page.getByLabel("Identifiant").fill("anthony");
    await page.getByLabel("Nom affiché").fill("Anthony");
    await page.getByLabel("Mot de passe (au moins 12 caractères)").fill("short");
    await page.getByLabel("Confirmer le mot de passe").fill("short");
    await page.getByRole("button", { name: "Créer le compte" }).click();
    await expect(page.getByRole("alert")).toContainText("au moins 12 caractères");

    await page.getByLabel("Mot de passe (au moins 12 caractères)").fill("a long enough password");
    await page.getByLabel("Confirmer le mot de passe").fill("a long enough password");
    await page.getByRole("button", { name: "Créer le compte" }).click();
    await expect(page.getByRole("img", { name: "QR code à scanner" })).toBeVisible();
    await page.getByLabel("Code à 6 chiffres").fill("123456");
    await page.getByRole("button", { name: "Valider" }).click();
    await expect(page.getByRole("list", { name: "Codes de secours" }).getByRole("listitem")).toHaveCount(10);
    await page.getByRole("button", { name: "J'ai noté mes codes" }).click();
    await expect(page.getByRole("button", { name: "Se connecter" })).toBeVisible();
    expect(api.bodies["POST /api/auth/setup"]).toEqual([{ username: "anthony", display_name: "Anthony", password: "a long enough password" }]);
    expect(api.bodies["POST /api/auth/totp/confirm"]).toEqual([{ username: "anthony", password: "a long enough password", code: "123456" }]);
  });

  for (const scheme of ["light", "dark"] as const) {
    test(`the first-start screen passes axe in ${scheme}`, async ({ page, api }) => {
      api.override("GET", "/api/auth/setup", (route) => route.fulfill({ json: { needed: true } }));
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
      await page.goto("/");
      await expect(page.getByRole("heading", { level: 1, name: "Premier lancement" })).toBeVisible();
      const results = await new AxeBuilder({ page }).analyze();
      expect(results.violations.flatMap((violation) => violation.nodes.map((node) => `${violation.id} ${node.target.join(" ")}`))).toEqual([]);
    });
  }

  test("logout returns to the login screen", async ({ page, api }) => {
    api.override("GET", "/api/auth/me", (route) => route.fulfill({ json: owner }));
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Votre portefeuille");
    api.override("GET", "/api/auth/me", (route) => route.fulfill({ status: 401, json: unauthenticated }));
    await page.getByRole("button", { name: "Se déconnecter" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Connexion" })).toBeVisible();
    expect(api.calls).toContain("POST /api/auth/logout");
  });
});
