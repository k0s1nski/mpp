import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test.describe("Portfolio", () => {
  test("shows totals, holdings and a freshness warning", async ({ page, api }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1, name: "Your portfolio" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Portfolio", exact: true })).toHaveAttribute("aria-current", "page");

    const summary = page.getByRole("region", { name: "Portfolio summary" });
    await expect(summary.getByText("Portfolio value")).toBeVisible();
    await expect(summary.getByText("3 holdings, in EUR")).toBeVisible();
    await expect(summary.getByText("4 purchases")).toBeVisible();

    const holdings = page.getByRole("region", { name: "Holdings" });
    await expect(holdings.getByRole("row")).toHaveCount(4); // header + 3 holdings
    await expect(holdings.getByRole("rowheader", { name: /AIR/ })).toBeVisible();
    await expect(holdings.getByText("No price yet")).toBeVisible();

    // MC is stale and NEWCO has no price: the indicator says so and links to Data.
    const freshness = page.getByRole("link", { name: "2 holdings need fresh prices" });
    await expect(freshness).toBeVisible();
    await freshness.click();
    await expect(page).toHaveURL(/#\/data$/);
    await expect(page.getByRole("heading", { level: 1, name: "Data" })).toBeVisible();
    expect(api.calls).toContain("GET /api/portfolio");
  });

  test("chart readout follows the keyboard", async ({ page, isMobile }) => {
    test.skip(isMobile, "keyboard interaction is covered on desktop");
    await page.goto("/");
    const chart = page.getByRole("img", { name: /Portfolio value over time/ });
    await expect(chart).toBeVisible();
    const readout = page.locator(".performance-panel .chart-readout");
    const lastValue = await readout.locator("strong").textContent();
    await chart.focus();
    await page.keyboard.press("Home");
    await expect(readout.locator("strong")).not.toHaveText(lastValue!);
    await expect(readout).toContainText("Invested");
    await page.keyboard.press("End");
    await expect(readout.locator("strong")).toHaveText(lastValue!);
  });

  test("selecting a row opens the holding", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("region", { name: "Holdings" }).getByRole("cell", { name: "15", exact: true }).click();
    await expect(page).toHaveURL(/#\/holding\/1$/);
    await expect(page.getByRole("heading", { level: 1, name: "AIR" })).toBeVisible();
  });

  test("adds a purchase with symbol search", async ({ page, api }) => {
    await page.goto("/");
    await page.getByRole("button", { name: "Add purchase" }).first().click();
    const dialog = page.getByRole("dialog", { name: "Add a purchase" });
    await expect(dialog).toBeVisible();

    await dialog.getByRole("combobox", { name: "Ticker or company" }).fill("san");
    await dialog.getByRole("option", { name: /SAN\.PA/ }).click();
    await expect(dialog.getByRole("combobox")).toHaveValue("SAN.PA");

    await dialog.getByLabel("Purchase date").fill("2026-11-20");
    await dialog.getByLabel("Price per share").fill("91.5");
    const submit = dialog.getByRole("button", { name: "Add purchase" });
    await expect(submit).toBeDisabled(); // needs shares or an amount
    await dialog.getByLabel("Or amount invested").fill("500");
    await submit.click();

    await expect(dialog).toBeHidden();
    expect(api.bodies["POST /api/positions"]).toEqual([
      { ticker: "SAN.PA", buying_date: "2026-11-20", buying_price_per_share: 91.5, exchange: "EPA", company_name: "Sanofi", invested_amount: 500, currency: "EUR" },
    ]);
  });

  test("shows the server's reason when saving fails", async ({ page, api }) => {
    api.override("POST", "/api/positions", (route) => route.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ detail: [{ msg: "Value error, Provide exactly one of quantity or invested_amount" }] }) }));
    await page.goto("/");
    await page.getByRole("button", { name: "Add purchase" }).first().click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox").fill("XYZ");
    await dialog.getByLabel("Price per share").fill("1");
    await dialog.getByLabel("Shares").fill("1");
    await dialog.getByRole("button", { name: "Add purchase" }).click();
    await expect(dialog.getByRole("alert")).toHaveText("Value error, Provide exactly one of quantity or invested_amount");
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
  });

  test("empty portfolio invites the first purchase", async ({ page, api }) => {
    api.override("GET", "/api/portfolio", (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify({ base_currency: "EUR", totals: { invested_amount: 0, current_value: 0, gain_loss: null, gain_loss_percent: null, daily_change: null, daily_change_percent: null }, currency_totals: {}, positions: [], requires_fx_conversion: false }) }));
    api.override("GET", "/api/portfolio/performance", (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify({ currency: "EUR", points: [], requires_fx_conversion: false }) }));
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "No holdings yet" })).toBeVisible();
    await page.getByRole("button", { name: "Add your first purchase" }).click();
    await expect(page.getByRole("dialog", { name: "Add a purchase" })).toBeVisible();
  });

  test("reports an unreachable backend", async ({ page, api }) => {
    api.override("GET", "/api/portfolio", (route) => route.abort("connectionrefused"));
    await page.goto("/");
    await expect(page.getByRole("alert")).toHaveText(/backend is unreachable/);
  });

  test("theme choice persists across reloads", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
    await page.getByRole("button", { name: "Switch to dark theme" }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await expect(page.getByRole("button", { name: "Switch to light theme" })).toBeVisible();
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("region", { name: "Holdings" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});

test("shows the new holding's price as soon as the backend has fetched it", async ({ page, api }) => {
  const { portfolio } = await import("./fixtures");
  const newHolding = {
    ...portfolio.positions[2], stock_id: 4, ticker: "SOP.PA", name: "Sopra Steria Group",
    lots: [{ id: 41, purchase_date: "2026-11-27", purchase_price: 170, quantity: 3, invested_amount: 510 }],
  };
  const priced = { ...newHolding, current_price: 171.8, current_price_date: "2026-11-26", current_value: 515.4 };
  // Before the save: original holdings. First read after it: the new holding without a
  // price (the backend is still fetching). Later reads: priced.
  let readsAfterSave: number | null = null;
  api.override("POST", "/api/positions", (route) => {
    readsAfterSave = 0;
    return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ id: 41, stock_id: 4 }) });
  });
  api.override("GET", "/api/portfolio", (route) => {
    let positions = portfolio.positions;
    if (readsAfterSave !== null) {
      readsAfterSave += 1;
      positions = [...portfolio.positions, readsAfterSave === 1 ? newHolding : priced];
    }
    return route.fulfill({ contentType: "application/json", body: JSON.stringify({ ...portfolio, positions }) });
  });

  await page.goto("/");
  await page.getByRole("button", { name: "Add purchase" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("combobox").fill("SOP.PA");
  await dialog.getByLabel("Purchase date").fill("2026-11-27");
  await dialog.getByLabel("Price per share").fill("170");
  await dialog.getByLabel("Shares").fill("3");
  await dialog.getByRole("button", { name: "Add purchase" }).click();

  const row = page.getByRole("region", { name: "Holdings" }).getByRole("row", { name: /SOP\.PA/ });
  await expect(row).toContainText("Fetching price…");
  // The page polls every 3 s; the next read returns the fetched price.
  await expect(row).toContainText("€171.80", { timeout: 8_000 });
  await expect(row).not.toContainText("Fetching price…");
});

test("a typed ticker is sent without a company name", async ({ page, api }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Add purchase" }).first().click();
  const dialog = page.getByRole("dialog");
  // Pick a suggestion, then change the ticker by hand: the picked name must not be sent.
  await dialog.getByRole("combobox").fill("san");
  await dialog.getByRole("option", { name: /SAN\.PA/ }).click();
  await dialog.getByRole("combobox").fill("SANX");
  await dialog.getByLabel("Price per share").fill("10");
  await dialog.getByLabel("Shares").fill("1");
  await dialog.getByRole("button", { name: "Add purchase" }).click();
  await expect(dialog).toBeHidden();
  expect(api.bodies["POST /api/positions"]?.[0]).not.toHaveProperty("company_name");
});
