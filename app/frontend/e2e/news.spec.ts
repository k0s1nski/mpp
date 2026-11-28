import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test.describe("News", () => {
  test("shows holding and industry reports for today", async ({ page }) => {
    await page.goto("/#/news");
    await expect(page.getByRole("heading", { level: 1, name: "News" })).toBeVisible();
    await expect(page.getByText("Friday, 27 November 2026")).toBeVisible();

    const holdings = page.getByRole("region", { name: "Your holdings" });
    await expect(holdings.getByText("2 articles")).toBeVisible();
    await holdings.getByRole("link", { name: "Airbus SE" }).click();
    await expect(page).toHaveURL(/#\/holding\/1$/);
    await page.goBack();

    const industries = page.getByRole("region", { name: "Industries" });
    await expect(industries.getByRole("article", { name: "Industrials" })).toBeVisible();
    await expect(industries.getByText("partial")).toBeVisible();
    await expect(industries.getByText("Neutral")).toBeVisible();
  });

  test("moves between days", async ({ page, api }) => {
    await page.goto("/#/news");
    await expect(page.getByRole("button", { name: "Next day" })).toBeDisabled();
    await page.getByRole("button", { name: "Previous day" }).click();
    await expect(page.getByText("Thursday, 26 November 2026")).toBeVisible();
    await expect(page.getByText(/No holding reports were collected for this day/)).toBeVisible();
    await page.getByRole("button", { name: "Today" }).click();
    await expect(page.getByRole("region", { name: "Your holdings" }).getByText("2 articles")).toBeVisible();
    await page.getByLabel("Report day").fill("2026-11-02");
    await expect.poll(() => api.calls).toContain("GET /api/news/reports/2026-11-02");
  });

  test("searches general news over a date range", async ({ page, api }) => {
    await page.goto("/#/news");
    const search = page.getByRole("region", { name: "Search all news" });
    await search.getByRole("searchbox", { name: "Search for" }).fill("ECB rates");
    await search.getByRole("button", { name: "Search" }).click();
    await expect(search.getByRole("link", { name: "ECB holds rates steady" })).toBeVisible();
    await expect(search.getByRole("listitem")).toHaveCount(2);
    expect(api.calls).toContain("GET /api/news/search?query=ECB+rates&published_after=2026-11-20&published_before=2026-11-27&limit=20");
  });

  test("explains when news search is not configured", async ({ page, api }) => {
    api.override("GET", "/api/news/search", (route) => route.fulfill({ status: 400, contentType: "application/json", body: JSON.stringify({ detail: "No MCP tool is assigned to the general news role." }) }));
    await page.goto("/#/news");
    const search = page.getByRole("region", { name: "Search all news" });
    await search.getByRole("searchbox").fill("anything");
    await search.getByRole("button", { name: "Search" }).click();
    await expect(search.getByRole("alert")).toHaveText("No MCP tool is assigned to the general news role.");
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/news");
    await expect(page.getByRole("region", { name: "Your holdings" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
