import { test as base, expect, type Page, type Route } from "@playwright/test";

/** Every test runs on Friday 27 November 2026, 10:00 Paris time. */
export const TODAY = "2026-11-27";

export const accounts = [
  { id: 1, name: "Trade Republic", kind: "cto", broker: "Trade Republic" },
  { id: 2, name: "Amundi PEE", kind: "employee_savings", broker: "Amundi" },
];

export const instruments = [
  { id: 1, symbol: "AIR.PA", name: "Airbus SE", isin: null, kind: "share", sector: "Industrials", industry: null, tracks_instrument_id: null },
  { id: 2, symbol: "SOP.PA", name: "Sopra Steria Group", isin: null, kind: "share", sector: "Technology", industry: null, tracks_instrument_id: null },
  { id: 3, symbol: "FCPE-SOPRA", name: "FCPE Sopra Steria Actions", isin: null, kind: "fund", sector: null, industry: null, tracks_instrument_id: 2 },
  { id: 4, symbol: "NEWCO.PA", name: "Newco", isin: null, kind: "share", sector: null, industry: null, tracks_instrument_id: null },
];

function position(fields: Record<string, unknown>) {
  return {
    kind: "share", quantity: "10.0000", locked_quantity: "0.0000", next_unlock: null, pmp: "100.00", invested: "1000.00",
    price: "110.00", price_date: "2026-11-26", value: "1100.00", value_is_estimate: false, unrealised: "100.00",
    realised: "0.00", dividends: "0.00", fees: "0.00", tax_if_sold: "30.00", net_if_sold: "1070.00", tax_note: null,
    missing: null, ...fields,
  };
}

export const positions = [
  position({ account_id: 1, instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE", group: "AIR.PA" }),
  position({ account_id: 1, instrument_id: 2, symbol: "SOP.PA", name: "Sopra Steria Group", group: "SOP.PA",
    quantity: "5.0000", pmp: "180.00", invested: "900.00", price: "200.00", value: "1000.00", unrealised: "100.00" }),
  position({ account_id: 2, instrument_id: 3, symbol: "FCPE-SOPRA", name: "FCPE Sopra Steria Actions", kind: "fund",
    group: "SOP.PA", quantity: "40.0000", locked_quantity: "25.0000", next_unlock: "2029-06-01", pmp: "40.00",
    invested: "1600.00", price: "45.00", value: "1800.00", value_is_estimate: true, unrealised: "200.00",
    tax_if_sold: "34.40", net_if_sold: "1765.60", tax_note: "Plus-value PEE : prélèvements sociaux uniquement (estimation)" }),
  position({ account_id: 1, instrument_id: 4, symbol: "NEWCO.PA", name: "Newco", group: "NEWCO.PA", price: null,
    price_date: null, value: null, unrealised: null, tax_if_sold: null, net_if_sold: null, missing: "no_price" }),
];

export const portfolio = {
  as_of: TODAY,
  positions,
  accounts: [
    { id: 1, name: "Trade Republic", kind: "cto", broker: "Trade Republic", value: "2100.00", invested: "1900.00",
      unrealised: "200.00", realised: "50.00", dividends: "12.00", incomplete: true, cash: "250.00" },
    { id: 2, name: "Amundi PEE", kind: "employee_savings", broker: "Amundi", value: "1800.00", invested: "1600.00",
      unrealised: "200.00", realised: "0.00", dividends: "0.00", incomplete: false, cash: null },
  ],
  exposure: [
    { group: "SOP.PA", name: "Sopra Steria Group", weight_pct: "71.79" },
    { group: "AIR.PA", name: "Airbus SE", weight_pct: "28.21" },
  ],
  totals: { value: "3900.00", invested: "3500.00", unrealised: "400.00", realised: "50.00", dividends: "12.00", incomplete: true },
};

/** Weekday points from 2026-07-01 to the given last day. */
export function weekdays(lastDay: string, start: number, drift: number) {
  const rows: { date: string; value: number }[] = [];
  const day = new Date("2026-07-01T00:00:00Z");
  let value = start;
  let index = 0;
  while (day.toISOString().slice(0, 10) <= lastDay) {
    if (day.getUTCDay() !== 0 && day.getUTCDay() !== 6) {
      value += drift + Math.sin(index / 3) * 1.8;
      rows.push({ date: day.toISOString().slice(0, 10), value: Math.round(value * 100) / 100 });
      index += 1;
    }
    day.setUTCDate(day.getUTCDate() + 1);
  }
  return rows;
}

export const performance = {
  start: "2026-07-01",
  series: weekdays("2026-11-26", 3500, 3).map((row) => ({ date: row.date, value: row.value, invested: 3500 })),
  xirr: 0.084,
  twr: 0.061,
  benchmark: { symbol: "^FCHI", return: 0.032 },
};

export const transactions = [
  { id: 1, account_id: 1, instrument_id: 1, kind: "buy", date: "2026-07-01", quantity: "10", unit_price: "100", fees: "1", amount: null, unlock_date: null, note: null },
  { id: 2, account_id: 2, instrument_id: 3, kind: "buy", date: "2026-07-02", quantity: "40", unit_price: "40", fees: "0", amount: null, unlock_date: "2029-06-01", note: null },
  { id: 3, account_id: 1, instrument_id: null, kind: "deposit", date: "2026-06-30", quantity: null, unit_price: null, fees: "0", amount: "3000", unlock_date: null, note: null },
];

export const jobRuns = [
  { id: 2, job: "daily", stage: "benchmark", status: "succeeded", started_at: "2026-11-26T17:31:00Z", finished_at: "2026-11-26T17:31:02Z", detail: { prices_saved: 1 } },
  { id: 1, job: "daily", stage: "prices", status: "failed", started_at: "2026-11-26T17:30:00Z", finished_at: "2026-11-26T17:31:00Z", detail: { prices_saved: 3, errors: { "NEWCO.PA": "no data" } } },
];

export type ApiMock = {
  /** Requests received, as "METHOD path?query". */
  calls: string[];
  /** Requests no mock handled; must stay empty. */
  unmocked: string[];
  bodies: Record<string, unknown[]>;
  override: (method: string, path: string | RegExp, handler: (route: Route) => Promise<void> | void) => void;
};

export function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

export async function mockApi(page: Page): Promise<ApiMock> {
  const calls: string[] = [];
  const unmocked: string[] = [];
  const bodies: Record<string, unknown[]> = {};
  const overrides: { method: string; path: string | RegExp; handler: (route: Route) => Promise<void> | void }[] = [];
  const polls: Record<string, number> = {};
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
    if (method === "GET" && path === "/api/accounts") return json(route, accounts);
    if (method === "POST" && path === "/api/accounts") return json(route, { id: 9, ...request.postDataJSON() }, 201);
    if (method === "GET" && path === "/api/instruments") return json(route, instruments);
    if (method === "GET" && path === "/api/instruments/search") return json(route, [{ symbol: "SAN.PA", name: "Sanofi", exchange: "PAR", kind: "share" }]);
    if (method === "POST" && path === "/api/instruments") return json(route, { id: 7, isin: null, sector: null, industry: null, tracks_instrument_id: null, ...request.postDataJSON() }, 201);
    if (method === "GET" && /^\/api\/instruments\/\d+\/nav$/.test(path)) return json(route, [{ date: "2026-11-02", nav: "44.10" }]);
    if (method === "POST" && /^\/api\/instruments\/\d+\/nav$/.test(path)) return json(route, request.postDataJSON(), 201);
    if (method === "GET" && path === "/api/transactions") return json(route, transactions);
    if (method === "POST" && path === "/api/transactions") return json(route, { id: 99, ...request.postDataJSON() }, 201);
    if (method === "PATCH" && /^\/api\/transactions\/\d+$/.test(path)) return json(route, { id: 1, ...request.postDataJSON() });
    if (method === "DELETE" && /^\/api\/transactions\/\d+$/.test(path)) return route.fulfill({ status: 204 });
    if (method === "GET" && path === "/api/collection/runs") return json(route, jobRuns);
    if (method === "POST" && path === "/api/collection/run") return json(route, { task_id: "collect-1" }, 202);
    const poll = /^\/api\/collection\/run\/(.+)$/.exec(path);
    if (method === "GET" && poll) {
      polls[poll[1]] = (polls[poll[1]] ?? 0) + 1;
      if (polls[poll[1]] === 1) return json(route, { status: "running", result: null, error: null });
      return json(route, { status: "succeeded", error: null, result: { success: true, stages: {} } });
    }
    if (method === "GET" && path === "/api/settings") {
      return json(route, { settings: [{ key: "OPENAI_MODEL", label: "OpenAI model", group: "Language model", kind: "string", value: "gpt-4o-mini", options: [], configured: true, restart_required: false, pending_restart: false, description: "" }] });
    }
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
