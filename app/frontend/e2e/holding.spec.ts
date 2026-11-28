import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test.describe("Holding detail", () => {
  test("shows price history with cost basis and purchase markers", async ({ page, api }) => {
    await page.goto("/#/holding/1");

    await expect(page.getByRole("heading", { level: 1, name: "AIR" })).toBeVisible();
    await expect(page.getByText("Airbus SE, priced in EUR")).toBeVisible();
    await expect(page.getByText(/Last close 26 Nov 2026, yesterday/)).toBeVisible();

    const chart = page.getByRole("img", { name: /AIR closing price/ });
    await expect(chart).toBeVisible();
    await expect(chart.locator(".chart-reference text")).toContainText("Your average cost");
    // 3-month range: both purchases (1 Sep, 15 Oct) are inside it.
    await expect(chart.locator(".chart-marker")).toHaveCount(2);

    await page.getByRole("button", { name: "1M" }).click();
    await expect(page.getByRole("button", { name: "1M" })).toHaveAttribute("aria-pressed", "true");
    await expect(chart.locator(".chart-marker")).toHaveCount(0);
    await page.getByRole("button", { name: "ALL" }).click();
    await expect(chart.locator(".chart-marker")).toHaveCount(2);
    expect(api.calls).toContain("GET /api/stocks/1/values");
  });

  test("lists purchases with their individual result", async ({ page, api }) => {
    await page.goto("/#/holding/1");
    const lots = page.getByRole("region", { name: "Purchases" });
    const rows = lots.getByRole("row");
    await expect(rows).toHaveCount(3);
    // (172.40 - 150) * 10 = +224.00 ; (172.40 - 165) * 5 = +37.00
    await expect(rows.nth(1)).toContainText("+€224.00");
    await expect(rows.nth(1)).toContainText("+14.93%");
    await expect(rows.nth(2)).toContainText("+€37.00");

    await lots.getByRole("button", { name: "Edit purchase of 1 Sept 2026" }).click();
    const dialog = page.getByRole("dialog", { name: "Edit AIR purchase" });
    await dialog.getByLabel("Shares").fill("12");
    await dialog.getByRole("button", { name: "Save changes" }).click();
    await expect(dialog).toBeHidden();
    expect(api.bodies["PATCH /api/positions/11"]).toEqual([{ buying_date: "2026-09-01", buying_price_per_share: 150, quantity: 12 }]);

    page.once("dialog", (confirm) => void confirm.accept());
    await lots.getByRole("button", { name: "Delete purchase of 15 Oct 2026" }).click();
    await expect.poll(() => api.calls).toContain("DELETE /api/positions/12");
  });

  test("shows the day's news and steps between days", async ({ page, api }) => {
    await page.goto("/#/holding/1");
    const news = page.getByRole("region", { name: "News" });
    // The news day starts at the last close (26 Nov), which has no report.
    await expect(news.getByText("No articles about AIR were collected for this day.")).toBeVisible();
    await expect(news.getByRole("button", { name: "Next day" })).toBeEnabled();
    await news.getByRole("button", { name: "Next day" }).click();
    await expect(news.getByText("Friday, 27 November 2026")).toBeVisible();
    await expect(news.getByRole("link", { name: "Airbus raises delivery target after strong November" })).toHaveAttribute("href", "https://news.example/airbus-deliveries");
    await expect(news.getByText("Positive")).toBeVisible();
    // A non-http(s) provider URL is shown as text, never as a link.
    await expect(news.getByText("Supply chain delays weigh on aerospace suppliers")).toBeVisible();
    await expect(news.getByRole("link", { name: "Supply chain delays weigh on aerospace suppliers" })).toHaveCount(0);
    await expect(news.getByRole("button", { name: "Next day" })).toBeDisabled();
    expect(api.calls).toEqual(expect.arrayContaining(["GET /api/news/reports/2026-11-26", "GET /api/news/reports/2026-11-27"]));
  });

  test("explains a holding without prices", async ({ page }) => {
    await page.goto("/#/holding/3");
    await expect(page.getByRole("heading", { level: 1, name: "NEWCO" })).toBeVisible();
    await expect(page.getByText("No price collected yet")).toBeVisible();
    await expect(page.getByText(/Not enough collected prices for a chart yet/)).toBeVisible();
  });

  test("unknown holding links back to the portfolio", async ({ page }) => {
    await page.goto("/#/holding/999");
    await expect(page.getByRole("heading", { name: "Holding not found" })).toBeVisible();
    await page.getByRole("link", { name: "Back to portfolio" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Your portfolio" })).toBeVisible();
  });

  test("breadcrumb and browser history work", async ({ page }) => {
    await page.goto("/");
    await page.getByRole("region", { name: "Allocation" }).getByRole("link", { name: /MC/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: "MC" })).toBeVisible();
    await expect(page.getByText(/Last close 14 Nov 2026, 13 days ago/)).toBeVisible();
    await page.goBack();
    await expect(page.getByRole("heading", { level: 1, name: "Your portfolio" })).toBeVisible();
    await page.goForward();
    await page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Portfolio" }).click();
    await expect(page).toHaveURL(/#\/$/);
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/holding/1");
    await expect(page.getByRole("img", { name: /AIR closing price/ })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
