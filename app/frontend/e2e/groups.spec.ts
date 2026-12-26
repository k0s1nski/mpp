import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test("home shows net worth per grouping, pockets taken off their parent", async ({ page }) => {
  await page.goto("/");
  const totals = page.getByRole("region", { name: "Patrimoine par regroupement" });
  await expect(totals.getByRole("article", { name: "Liquidités" })).toContainText("1 000,00");
  await expect(page.getByRole("region", { name: "Patrimoine net" })).toContainText("5 150,00");
  await expectNoHorizontalScroll(page);
});

test("rename Liquidités, move a Revolut pocket to a new group, home totals update", async ({ page, api }) => {
  await page.goto("/#/settings?partie=donnees");
  const section = page.getByRole("region", { name: "Regroupements" });
  const name = section.getByLabel("Nom du regroupement Liquidités");
  await name.fill("Trésorerie");
  await name.press("Enter");
  await expect(section.getByLabel("Nom du regroupement Trésorerie")).toBeVisible();

  await section.getByRole("button", { name: "Nouveau regroupement" }).click();
  await section.getByLabel("Nom du regroupement", { exact: true }).fill("Projets");
  await section.getByRole("button", { name: "Créer" }).click();
  await expect(section.getByLabel("Nom du regroupement Projets")).toBeVisible();

  await section.getByLabel("Regroupement de Coffre Voyage").selectOption({ label: "Projets" });
  await expect.poll(() => api.calls.filter((call) => call === "PATCH /api/accounts/4").length).toBe(1);

  await page.goto("/");
  const totals = page.getByRole("region", { name: "Patrimoine par regroupement" });
  await expect(totals.getByRole("article", { name: "Trésorerie" })).toContainText("700,00");
  await expect(totals.getByRole("article", { name: "Projets" })).toContainText("300,00");
  await expect(page.getByRole("region", { name: "Patrimoine net" })).toContainText("5 150,00");
});

test("a grouping that still holds accounts cannot be deleted", async ({ page }) => {
  await page.goto("/#/settings?partie=donnees");
  const section = page.getByRole("region", { name: "Regroupements" });
  await section.getByRole("row", { name: /Liquidités/ }).getByRole("button", { name: "Supprimer" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Supprimer" }).click();
  await expect(section.getByRole("alert")).toContainText("Déplacez d'abord les comptes");
});

test("adding a pocket asks for its parent, amount and grouping", async ({ page, api }) => {
  await page.goto("/#/settings?partie=donnees");
  const section = page.getByRole("region", { name: "Regroupements" });
  await section.getByRole("button", { name: "Ajouter une poche" }).click();
  await section.getByLabel("Nom de la poche").fill("Impôts");
  await section.getByLabel("Montant (€)").fill("150,50");
  await section.getByRole("button", { name: "Ajouter la poche" }).click();
  await expect(section.getByText("Poche de Revolut")).toHaveCount(2);
  expect(api.bodies["POST /api/accounts"]).toContainEqual({
    name: "Impôts", kind: "pocket", broker: "Revolut", parent_account_id: 3, manual_balance: "150.50",
  });
});
