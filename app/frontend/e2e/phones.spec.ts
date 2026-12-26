import { expect, test } from "./fixtures";

const pairing = { id: "a".repeat(32), state: "open", expires_at: "2026-11-27T09:10:00+00:00", device_name: null, address: null, code: null };
const enrolled = { ...pairing, state: "enrolled", device_name: "Pixel 10", address: "192.168.1.50", code: "042137" };

test.describe("Ajouter un téléphone (ADR 0031)", () => {
  test("the owner scans, compares the number and accepts with a second code", async ({ page, api }) => {
    const codes: (string | undefined)[] = [];
    let accepted: unknown;
    api.override("POST", "/api/pairing", (route) => {
      codes.push(route.request().headers()["x-totp-code"]);
      return route.fulfill({ status: 201, json: { ...pairing, qr: '{"v":1,"secret":"s"}' } });
    });
    let polls = 0;
    api.override("GET", `/api/pairing/${pairing.id}`, (route) => route.fulfill({ json: ++polls > 1 ? enrolled : pairing }));
    api.override("POST", `/api/pairing/${pairing.id}/accept`, (route) => {
      codes.push(route.request().headers()["x-totp-code"]);
      accepted = route.request().postDataJSON();
      return route.fulfill({ json: { device_id: 6, name: "Pixel 10" } });
    });

    await page.goto("/#/settings?partie=compte");
    await page.getByRole("button", { name: "Ajouter un téléphone" }).click();
    const dialog = page.getByRole("dialog", { name: "Ajouter un téléphone" });
    await dialog.getByLabel(/Code de votre application/).fill("111111");
    await dialog.getByRole("button", { name: "Afficher le QR code" }).click();
    await expect(dialog.getByRole("img", { name: /QR code/ }).locator("svg")).toBeVisible();
    await expect(dialog.getByLabel("Numéro à comparer")).toHaveText("042 137", { timeout: 10_000 });
    await expect(dialog.getByText("192.168.1.50")).toBeVisible();
    await dialog.getByLabel(/Code de votre application/).fill("222222");
    await dialog.getByRole("button", { name: "Accepter ce téléphone" }).click();
    await expect(dialog.getByRole("status")).toContainText("Pixel 10 est accepté");
    expect(codes).toEqual(["111111", "222222"]);
    expect(accepted).toEqual({ code: "042137" });
  });

  test("a reused code is explained, and leaving refuses the phone", async ({ page, api }) => {
    let tries = 0;
    api.override("POST", "/api/pairing", (route) => (++tries === 1
      ? route.fulfill({ status: 403, json: { detail: { code: "totp_reused", message: "Ce code a déjà servi : attendez le suivant." } } })
      : route.fulfill({ status: 201, json: { ...pairing, qr: "{}" } })));
    api.override("GET", `/api/pairing/${pairing.id}`, (route) => route.fulfill({ json: enrolled }));
    api.override("POST", `/api/pairing/${pairing.id}/refuse`, (route) => route.fulfill({ status: 204 }));
    await page.goto("/#/settings?partie=compte");
    await page.getByRole("button", { name: "Ajouter un téléphone" }).click();
    const dialog = page.getByRole("dialog", { name: "Ajouter un téléphone" });
    for (const code of ["111111", "222222"]) {
      await dialog.getByLabel(/Code de votre application/).fill(code);
      await dialog.getByRole("button", { name: "Afficher le QR code" }).click();
      if (code === "111111") await expect(dialog.getByRole("alert")).toContainText("a déjà servi");
    }
    await dialog.getByRole("button", { name: "Refuser" }).click({ timeout: 10_000 });
    await expect(dialog).toHaveCount(0);
    await expect.poll(() => api.calls).toContain(`POST /api/pairing/${pairing.id}/refuse`);
  });

  test("elsewhere than on the internal address, the page says where to go", async ({ page, api }) => {
    api.override("GET", "/api/pairing/console", (route) => route.fulfill({ json: { allowed: false, reason: "not_console", hosts: ["mpp.home.lan"] } }));
    await page.goto("/#/settings?partie=compte");
    await expect(page.getByText("Un téléphone ne s'ajoute que depuis l'adresse interne : http://mpp.home.lan.")).toBeVisible();
    await expect(page.getByRole("button", { name: "Ajouter un téléphone" })).toHaveCount(0);
  });

  test("attempts are listed and a ban can be lifted", async ({ page, api }) => {
    await page.goto("/#/settings?partie=compte");
    const attempts = page.getByRole("region", { name: "Tentatives d'accès" });
    await expect(attempts.getByText("Connexion sans téléphone accepté")).toBeVisible();
    await expect(attempts.getByText("Internet")).toBeVisible();
    await attempts.getByRole("button", { name: "Lever" }).click();
    await expect.poll(() => api.calls).toContain("POST /api/security/bans/lift");
  });
});
