import { test as base, expect, type Page, type Route } from "@playwright/test";

/** Every test runs on Friday 27 November 2026, 10:00 Paris time. */
export const TODAY = "2026-11-27";

type Lot = { id: number; purchase_date: string; purchase_price: number; quantity: number; invested_amount: number };

function position(stockId: number, ticker: string, name: string, lots: Lot[], price: number | null, priceDate: string | null, previous: number | null, weight: number | null) {
  const quantity = lots.reduce((sum, lot) => sum + lot.quantity, 0);
  const invested = lots.reduce((sum, lot) => sum + lot.invested_amount, 0);
  const value = price === null ? null : price * quantity;
  return {
    stock_id: stockId,
    ticker,
    name,
    currency: "EUR",
    quantity,
    invested_amount: invested,
    average_cost_per_share: invested / quantity,
    current_price: price,
    current_price_date: priceDate,
    current_value: value,
    gain_loss: value === null ? null : value - invested,
    gain_loss_percent: value === null ? null : ((value - invested) / invested) * 100,
    daily_change: price === null || previous === null ? null : (price - previous) * quantity,
    daily_change_percent: price === null || previous === null ? null : ((price - previous) / previous) * 100,
    weight_percent: weight,
    lots,
  };
}

export const positions = [
  position(1, "AIR", "Airbus SE", [
    { id: 11, purchase_date: "2026-09-01", purchase_price: 150, quantity: 10, invested_amount: 1500 },
    { id: 12, purchase_date: "2026-10-15", purchase_price: 165, quantity: 5, invested_amount: 825 },
  ], 172.4, "2026-11-26", 170.1, 70.2),
  position(2, "MC", "LVMH Moët Hennessy", [
    { id: 21, purchase_date: "2026-08-20", purchase_price: 640, quantity: 2, invested_amount: 1280 },
  ], 612.5, "2026-11-14", 615, 29.8),
  position(3, "NEWCO", "Newco Industries", [
    { id: 31, purchase_date: "2026-11-20", purchase_price: 12, quantity: 50, invested_amount: 600 },
  ], null, null, null, null),
];

const invested = positions.reduce((sum, item) => sum + item.invested_amount, 0);
const value = positions.reduce((sum, item) => sum + (item.current_value ?? 0), 0);

export const portfolio = {
  base_currency: "EUR",
  totals: {
    invested_amount: invested,
    current_value: value,
    gain_loss: value - invested,
    gain_loss_percent: ((value - invested) / invested) * 100,
    daily_change: positions.reduce((sum, item) => sum + (item.daily_change ?? 0), 0),
    daily_change_percent: 0.84,
  },
  currency_totals: {},
  positions,
  requires_fx_conversion: false,
};

/** Weekday closes from 2026-07-01 to the given last day. */
function weekdayCloses(lastDay: string, start: number, drift: number) {
  const rows: { date: string; close: number }[] = [];
  const day = new Date("2026-07-01T00:00:00Z");
  let close = start;
  let index = 0;
  while (day.toISOString().slice(0, 10) <= lastDay) {
    if (day.getUTCDay() !== 0 && day.getUTCDay() !== 6) {
      close += drift + Math.sin(index / 3) * 1.8;
      rows.push({ date: day.toISOString().slice(0, 10), close: Math.round(close * 100) / 100 });
      index += 1;
    }
    day.setUTCDate(day.getUTCDate() + 1);
  }
  return rows;
}

export const stockValues: Record<number, unknown[]> = {
  1: weekdayCloses("2026-11-26", 140, 0.3).map((row, index) => ({
    id: index + 1, stock_id: 1, date: row.date, open: row.close, high: row.close + 1, low: row.close - 1,
    close: row.close, adjusted_close: null, volume: 1000, currency: "EUR", provider: "mcp",
  })),
  2: [],
  3: [],
};

export const performance = {
  currency: "EUR",
  requires_fx_conversion: false,
  points: weekdayCloses("2026-11-26", 3600, 3).slice(-60).map((row) => ({ date: row.date, value: row.close, invested_amount: 3605 })),
};

export const reports: Record<string, unknown> = {
  [TODAY]: {
    report_date: TODAY,
    stock_reports: [
      {
        scope_key: "1", scope_label: "Airbus SE", title: "Airbus SE", article_count: 2, status: "complete",
        articles: [
          { id: 101, title: "Airbus raises delivery target after strong November", description: "The planemaker now expects more deliveries this year.", url: "https://news.example/airbus-deliveries", source: "Reuters", published_at: "2026-11-27T07:30:00Z", sentiment_score: 0.6 },
          { id: 102, title: "Supply chain delays weigh on aerospace suppliers", description: null, url: "javascript:alert(1)", source: "Les Echos", published_at: "2026-11-27T06:00:00Z", sentiment_score: -0.4 },
        ],
      },
    ],
    industry_reports: [
      {
        scope_key: "industrials", scope_label: "Industrials", title: "Industrials", article_count: 1, status: "partial",
        articles: [{ id: 201, title: "European industrial output edges up", description: "Factory activity improved for a second month.", url: "https://news.example/industry", source: "Bloomberg", published_at: "2026-11-27T05:00:00Z", sentiment_score: 0.05 }],
      },
    ],
  },
};

export const searchResults = {
  articles: [
    { id: "s1", title: "ECB holds rates steady", url: "https://news.example/ecb", description: "Policymakers kept the deposit rate unchanged.", published_at: "2026-11-26T13:00:00Z", source: "FT" },
    { id: "s2", title: "Euro area inflation slows", url: "https://news.example/inflation", description: "Inflation fell to 2.1%.", published_at: "2026-11-25T09:00:00Z", source: "Reuters" },
  ],
};

export type ApiMock = {
  /** Requests received, as "METHOD path". */
  calls: string[];
  /** Requests no mock handled; must stay empty. */
  unmocked: string[];
  bodies: Record<string, unknown[]>;
  override: (method: string, path: string | RegExp, handler: (route: Route) => Promise<void> | void) => void;
};

function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

export async function mockApi(page: Page): Promise<ApiMock> {
  const calls: string[] = [];
  const unmocked: string[] = [];
  const bodies: Record<string, unknown[]> = {};
  const overrides: { method: string; path: string | RegExp; handler: (route: Route) => Promise<void> | void }[] = [];
  const collectionPolls: Record<string, number> = {};

  await page.clock.setFixedTime(new Date(`${TODAY}T10:00:00+01:00`));
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    calls.push(`${method} ${path}${url.search}`);
    if (request.postData()) (bodies[`${method} ${path}`] ??= []).push(request.postDataJSON());

    const override = overrides.find((item) => item.method === method && (typeof item.path === "string" ? item.path === path : item.path.test(path)));
    if (override) return override.handler(route);

    if (method === "GET" && path === "/api/portfolio") return json(route, portfolio);
    if (method === "GET" && path === "/api/portfolio/performance") return json(route, performance);
    const values = /^\/api\/stocks\/(\d+)\/values$/.exec(path);
    if (method === "GET" && values) return json(route, stockValues[Number(values[1])] ?? []);
    if (method === "GET" && /^\/api\/stocks\/\d+\/news$/.test(path)) return json(route, []);
    const report = /^\/api\/news\/reports\/(\d{4}-\d{2}-\d{2})$/.exec(path);
    if (method === "GET" && report) return json(route, reports[report[1]] ?? { report_date: report[1], stock_reports: [], industry_reports: [] });
    if (method === "GET" && path === "/api/news/search") return json(route, searchResults);
    if (method === "GET" && path === "/api/stocks/search") return json(route, [{ symbol: "SAN.PA", name: "Sanofi", exchange: "EPA", currency: "EUR", region: "France" }]);
    if (method === "POST" && path === "/api/positions") return json(route, { id: 99 }, 201);
    if (method === "PATCH" && /^\/api\/positions\/\d+$/.test(path)) return json(route, { id: 11 });
    if (method === "DELETE" && /^\/api\/positions\/\d+$/.test(path)) return route.fulfill({ status: 204 });
    if (method === "POST" && path === "/api/collection/run") return json(route, { task_id: "collect-1", status: "queued" }, 202);
    const poll = /^\/api\/collection\/run\/(.+)$/.exec(path);
    if (method === "GET" && poll) {
      collectionPolls[poll[1]] = (collectionPolls[poll[1]] ?? 0) + 1;
      if (collectionPolls[poll[1]] === 1) return json(route, { task_id: poll[1], status: "running", result: null, error: null });
      return json(route, { task_id: poll[1], status: "succeeded", error: null, result: { prices: { stocks_processed: 3, rows_saved: 42 }, news_sync: true, summaries: { generated: 2 } } });
    }
    if (method === "POST" && path === "/api/run-agent") return json(route, { task_id: "agent-1", status: "queued" }, 202);
    if (method === "GET" && /^\/api\/run-agent\/.+$/.test(path)) return json(route, { task_id: "agent-1", status: "succeeded", error: null });
    if (method === "GET" && path === "/api/settings") {
      return json(route, { settings: [{ key: "OPENAI_MODEL", label: "OpenAI model", group: "Language model", kind: "string", value: "gpt-4o-mini", options: [], configured: true, restart_required: false, pending_restart: false, description: "Model used for summaries." }] });
    }
    if (method === "GET" && path === "/api/settings/mcp") return json(route, { servers: [], roles: [], role_assignments: {} });
    unmocked.push(`${method} ${path}`);
    return json(route, { detail: `Unmocked ${method} ${path}` }, 501);
  });

  return {
    calls,
    unmocked,
    bodies,
    override: (method, path, handler) => { overrides.unshift({ method, path, handler }); },
  };
}

export const test = base.extend<{ api: ApiMock }>({
  // auto: every test gets the mocks and the frozen clock, even if it never names `api`.
  api: [async ({ page }, use) => {
    const api = await mockApi(page);
    await use(api);
    // Any request the mocks did not know about is a test bug or a contract drift.
    expect(api.unmocked).toEqual([]);
  }, { auto: true }],
});

export { expect };

/** The page must never scroll horizontally (mobile layout check). */
export async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page is wider than the viewport").toBeLessThanOrEqual(1);
}
