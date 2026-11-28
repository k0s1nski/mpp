import { expect, expectNoHorizontalScroll, test } from "./fixtures";

test.describe("Data", () => {
  test("summarises freshness and lists the stalest holdings first", async ({ page }) => {
    await page.goto("/#/data");
    const summary = page.getByRole("region", { name: "Data summary" });
    await expect(summary.getByText("26 Nov 2026")).toBeVisible();
    await expect(summary.getByText("1 of 3")).toBeVisible();
    await expect(summary.getByText("1 stale, 1 without a price")).toBeVisible();
    await expect(summary.getByText("3", { exact: true })).toBeVisible(); // articles today

    const rows = page.getByRole("region", { name: "Price freshness by holding" }).getByRole("row");
    await expect(rows.nth(1)).toContainText("NEWCO");
    await expect(rows.nth(1)).toContainText("No price");
    await expect(rows.nth(2)).toContainText("MC");
    await expect(rows.nth(2)).toContainText("Stale");
    await expect(rows.nth(2)).toContainText("13 days ago");
    await expect(rows.nth(3)).toContainText("Current");
  });

  test("runs a collection for one holding and reports the result", async ({ page, api }) => {
    await page.goto("/#/data");
    const job = page.getByRole("region", { name: "Market data collection" });
    await job.getByLabel("Holdings to collect").selectOption({ label: "MC, LVMH Moët Hennessy" });
    await job.getByRole("button", { name: "Run collection" }).click();

    await expect(job.getByRole("button", { name: /Working/ })).toBeDisabled();
    await expect(job.getByRole("status")).toContainText(/Queued|Running/);
    await expect(job.getByRole("status")).toHaveText("Collection finished: 3 holdings processed, 42 prices saved, 2 summaries written, news synced.", { timeout: 10_000 });
    await expect(job.getByText("Finished", { exact: true })).toBeVisible();
    await expect(job.getByRole("button", { name: "Run collection" })).toBeEnabled();

    expect(api.bodies["POST /api/collection/run"]).toEqual([{ stock_id: 2 }]);
    // The portfolio is reloaded once the run finishes.
    expect(api.calls.filter((call) => call === "GET /api/portfolio").length).toBeGreaterThanOrEqual(2);
  });

  test("runs the stock update", async ({ page, api }) => {
    await page.goto("/#/data");
    const job = page.getByRole("region", { name: "Stock update" });
    await job.getByRole("button", { name: "Run stock update" }).click();
    await expect(job.getByRole("status")).toHaveText(/Stock update finished/, { timeout: 10_000 });
    expect(api.calls).toEqual(expect.arrayContaining(["POST /api/run-agent", "GET /api/run-agent/agent-1"]));
  });

  test("explains a run that is already in progress", async ({ page, api }) => {
    api.override("POST", "/api/run-agent", (route) => route.fulfill({ status: 409, contentType: "application/json", body: JSON.stringify({ detail: "An agent run is already queued or running." }) }));
    await page.goto("/#/data");
    const job = page.getByRole("region", { name: "Stock update" });
    await job.getByRole("button", { name: "Run stock update" }).click();
    await expect(job.getByRole("alert")).toHaveText("An agent run is already queued or running.");
    await expect(job.getByText("Failed", { exact: true })).toBeVisible();
  });

  test("explains a rejected origin", async ({ page, api }) => {
    api.override("POST", "/api/collection/run", (route) => route.fulfill({ status: 403, contentType: "application/json", body: "{}" }));
    await page.goto("/#/data");
    const job = page.getByRole("region", { name: "Market data collection" });
    await job.getByRole("button", { name: "Run collection" }).click();
    await expect(job.getByRole("alert")).toContainText("TRUSTED_SETTINGS_ORIGINS");
  });

  test("reports a failed run", async ({ page, api }) => {
    api.override("GET", /^\/api\/collection\/run\/.+$/, (route) => route.fulfill({ contentType: "application/json", body: JSON.stringify({ task_id: "collect-1", status: "failed", result: null, error: "Collection failed. Check server logs for task collect-1." }) }));
    await page.goto("/#/data");
    const job = page.getByRole("region", { name: "Market data collection" });
    await job.getByRole("button", { name: "Run collection" }).click();
    await expect(job.getByRole("alert")).toHaveText("Collection failed. Check server logs for task collect-1.", { timeout: 10_000 });
  });

  test("fits the viewport", async ({ page }) => {
    await page.goto("/#/data");
    await expect(page.getByRole("region", { name: "Stock update" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
