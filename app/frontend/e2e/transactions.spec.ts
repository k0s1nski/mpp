import { expect, expectNoHorizontalScroll, json, test } from "./fixtures";

const SELL_TOO_MUCH = "Cette vente dépasse la quantité détenue à cette date.";

test.describe("Opérations", () => {
  test("adds a buy with an amount and keeps the dialog open with add another", async ({ page, api }) => {
    await page.goto("/#/transactions");
    await page.getByRole("button", { name: "Ajouter une opération" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Nouvelle opération" });
    await dialog.getByLabel("Compte", { exact: true }).selectOption("1");
    await dialog.getByLabel("Type").selectOption("buy");
    await dialog.getByRole("combobox", { name: "Valeur" }).fill("san");
    await dialog.getByRole("option", { name: /SAN\.PA/ }).click();
    await dialog.getByLabel("Date").fill("2026-11-20");
    await dialog.getByLabel("Prix unitaire").fill("91.5");
    await dialog.getByLabel("Ou montant investi").fill("500");
    await dialog.getByLabel("Frais").fill("1");
    await dialog.getByRole("button", { name: "Enregistrer et ajouter un autre" }).click();

    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("status")).toHaveText("Opération enregistrée.");
    await expect(dialog.getByLabel("Compte", { exact: true })).toHaveValue("1");
    await expect(dialog.getByLabel("Type")).toHaveValue("buy");
    await expect(dialog.getByLabel("Prix unitaire")).toHaveValue("");
    expect(api.bodies["POST /api/instruments"]).toEqual([{ symbol: "SAN.PA", name: "Sanofi", kind: "share" }]);
    expect(api.bodies["POST /api/transactions"]).toEqual([
      { account_id: 1, instrument_id: 7, kind: "buy", date: "2026-11-20", unit_price: 91.5, amount: 500, fees: 1 },
    ]);
  });

  test("shows the server message when a sell exceeds holdings", async ({ page, api }) => {
    api.override("POST", "/api/transactions", (route) => json(route, { detail: SELL_TOO_MUCH }, 422));
    await page.goto("/#/transactions");
    await page.getByRole("button", { name: "Ajouter une opération" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Nouvelle opération" });
    await dialog.getByLabel("Compte", { exact: true }).selectOption("1");
    await dialog.getByLabel("Type").selectOption("sell");
    await dialog.getByRole("combobox", { name: "Valeur" }).fill("AIR");
    await dialog.getByRole("option", { name: /AIR\.PA/ }).click();
    await dialog.getByLabel("Prix unitaire").fill("120");
    await dialog.getByLabel("Quantité").fill("500");
    await dialog.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect(dialog.getByRole("alert")).toHaveText(SELL_TOO_MUCH);
  });

  test("shows unlock date only for employee-savings accounts", async ({ page }) => {
    await page.goto("/#/transactions");
    await page.getByRole("button", { name: "Ajouter une opération" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Nouvelle opération" });
    await dialog.getByLabel("Compte", { exact: true }).selectOption("1");
    await expect(dialog.getByLabel("Date de déblocage")).toHaveCount(0);
    await dialog.getByLabel("Compte", { exact: true }).selectOption("2");
    await expect(dialog.getByLabel("Date de déblocage")).toBeVisible();
  });

  test("a dividend asks for an amount, not a price", async ({ page }) => {
    await page.goto("/#/transactions");
    await page.getByRole("button", { name: "Ajouter une opération" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Nouvelle opération" });
    await dialog.getByLabel("Type").selectOption("dividend");
    await expect(dialog.getByLabel("Montant")).toBeVisible();
    await expect(dialog.getByLabel("Prix unitaire")).toHaveCount(0);
  });

  test("creates an account inline", async ({ page, api }) => {
    await page.goto("/#/transactions");
    await page.getByRole("button", { name: "Ajouter une opération" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Nouvelle opération" });
    await dialog.getByRole("button", { name: "Nouveau compte" }).click();
    await dialog.getByLabel("Nom du compte").fill("Boursorama");
    await dialog.getByLabel("Type de compte").selectOption("cto");
    await dialog.getByLabel("Courtier").fill("Boursorama");
    await dialog.getByRole("button", { name: "Créer le compte" }).click();
    await expect(dialog.getByLabel("Compte", { exact: true })).toHaveValue("9");
    expect(api.bodies["POST /api/accounts"]).toEqual([{ name: "Boursorama", kind: "cto", broker: "Boursorama" }]);
  });

  test("lists transactions and deletes one after confirmation", async ({ page, api }) => {
    await page.goto("/#/transactions");
    const table = page.getByRole("region", { name: "Historique" });
    await expect(table.getByRole("row")).toHaveCount(4);
    await expect(table.getByText("Dépôt")).toBeVisible();
    page.once("dialog", (dialog) => void dialog.accept());
    await table.getByRole("button", { name: "Supprimer l'opération du 1 juil. 2026" }).click();
    await expect.poll(() => api.calls).toContain("DELETE /api/transactions/1");
  });

  test("records a fund NAV", async ({ page, api }) => {
    await page.goto("/#/transactions");
    await page.getByRole("button", { name: "Valeur liquidative FCPE-SOPRA" }).click();
    const dialog = page.getByRole("dialog", { name: "Valeur liquidative" });
    await expect(dialog.getByText("44,10 €")).toBeVisible();
    await dialog.getByLabel("Date").fill("2026-11-26");
    await dialog.getByLabel("Valeur par part").fill("45.2");
    await dialog.getByRole("button", { name: "Enregistrer" }).click();
    await expect(dialog).toBeHidden();
    expect(api.bodies["POST /api/instruments/3/nav"]).toEqual([{ date: "2026-11-26", nav: 45.2 }]);
  });

  test("refreshes data and lists the latest runs", async ({ page, api }) => {
    await page.goto("/#/transactions");
    const data = page.getByRole("region", { name: "Données" });
    await expect(data.getByText("NEWCO.PA")).toBeVisible();
    await data.getByRole("button", { name: "Actualiser les données" }).click();
    await expect(data.getByRole("status")).toHaveText("Données actualisées.");
    expect(api.calls).toContain("POST /api/collection/run");
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/transactions");
    await expect(page.getByRole("region", { name: "Historique" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
