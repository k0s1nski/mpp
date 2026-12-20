import { expect, expectNoHorizontalScroll, json, test } from "./fixtures";

test("asking a question shows the answer with the screen it comes from", async ({ page, api }) => {
  await page.goto("/#/assistant");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Assistant");
  await page.getByLabel("Votre question").fill("Quel est mon patrimoine ?");
  await page.getByRole("button", { name: "Envoyer" }).click();

  const messages = page.getByRole("list", { name: "Messages" });
  await expect(messages).toContainText("Quel est mon patrimoine ?");
  await expect(messages).toContainText("Ton patrimoine net est de 5 150,00 €.");
  await expect(messages.getByRole("link", { name: "Portefeuille" })).toHaveAttribute("href", "#/");
  await expect(page.getByText("chiffres issus de vos données")).toBeVisible();
  expect(api.bodies["POST /api/assistant/conversations"]).toEqual([{ question: "Quel est mon patrimoine ?" }]);
  expect(api.bodies["POST /api/assistant/conversations/2/messages"]).toEqual([{ question: "Quel est mon patrimoine ?" }]);
  await expect(page.getByRole("region", { name: "Conversations" })).toContainText("Quel est mon patrimoine ?");
  await expectNoHorizontalScroll(page);
});

test("a suggestion is sent as the first question", async ({ page, api }) => {
  await page.goto("/#/assistant");
  await page.getByRole("button", { name: "Quelles valeurs sont en zone d'achat ?" }).click();
  await expect(page.getByRole("list", { name: "Messages" })).toContainText("Ton patrimoine net");
  expect(api.bodies["POST /api/assistant/conversations"]).toEqual([{ question: "Quelles valeurs sont en zone d'achat ?" }]);
});

test("an earlier conversation opens and can be deleted", async ({ page, api }) => {
  await page.goto("/#/assistant");
  await page.getByRole("button", { name: /Mes dividendes/ }).click();
  const messages = page.getByRole("list", { name: "Messages" });
  await expect(messages).toContainText("Tu as reçu 18,00 € de dividendes nets en 2026.");
  await expect(messages.getByRole("link", { name: "Revenus et frais" })).toBeVisible();
  await page.getByRole("button", { name: "Supprimer" }).click();
  await expect.poll(() => api.calls).toContain("DELETE /api/assistant/conversations/1");
  await expect(page.getByText("Aucune conversation pour l'instant.")).toBeVisible();
});

test("a discarded answer is shown as such, and a refused question keeps its text", async ({ page, api }) => {
  api.override("POST", /\/messages$/, (route) => route.fulfill({
    status: 200, contentType: "text/event-stream",
    body: `data: ${JSON.stringify({ type: "answer", message: { id: 50, role: "assistant", content: "Je n'ai pas pu rédiger une réponse dont chaque chiffre vient de tes données.", tools: ["portefeuille"], links: [{ label: "Portefeuille", href: "#/" }], outcome: "fallback", created_at: "2026-11-27T09:00:00+00:00" } })}\n\n`,
  }));
  await page.goto("/#/assistant");
  await page.getByLabel("Votre question").fill("Et demain ?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("list", { name: "Messages" })).toContainText("Je n'ai pas pu rédiger");
  await expect(page.getByText("chiffres issus de vos données")).toHaveCount(0);

  api.override("POST", /\/messages$/, (route) => json(route, { detail: { code: "assistant_rate_limited", message: "Trop de questions en une heure : réessayez plus tard." } }, 429));
  await page.getByLabel("Votre question").fill("Encore une");
  await page.getByRole("button", { name: "Envoyer" }).click();
  await expect(page.getByRole("alert")).toContainText("Trop de questions");
  await expect(page.getByLabel("Votre question")).toHaveValue("Encore une");
});

test("a disabled assistant says where to turn it on", async ({ page, api }) => {
  api.override("GET", "/api/assistant/status", (route) => json(route, { enabled: false, retention_days: 30 }));
  await page.goto("/#/assistant");
  await expect(page.getByText("Réglages › Assistant")).toBeVisible();
  await expect(page.getByLabel("Votre question")).toHaveCount(0);
});
