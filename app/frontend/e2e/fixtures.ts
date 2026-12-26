import { mkdirSync, writeFileSync } from "node:fs";
import { randomUUID } from "node:crypto";
import { test as base, expect, type Page, type Route } from "@playwright/test";

/** Where E2E_COVERAGE=1 runs leave each test's Istanbul counters (merged by e2e/coverage-report.ts). */
export const COVERAGE_DIR = "coverage/.e2e";

async function saveCoverage(page: Page) {
  if (!process.env.E2E_COVERAGE || page.isClosed()) return;
  const coverage = await page.evaluate(() => (window as unknown as { __coverage__?: unknown }).__coverage__).catch(() => undefined);
  if (!coverage) return;
  mkdirSync(COVERAGE_DIR, { recursive: true });
  writeFileSync(`${COVERAGE_DIR}/${randomUUID()}.json`, JSON.stringify(coverage));
}

/** Every test runs on Friday 27 November 2026, 10:00 Paris time. */
export const TODAY = "2026-11-27";

export const accounts = [
  { id: 1, name: "Trade Republic", kind: "cto", broker: "Trade Republic" },
  { id: 2, name: "Amundi PEE", kind: "employee_savings", broker: "Amundi" },
];

/** Bank accounts and a manual pocket (Réglages › Regroupements, ADR 0020). */
export const bankAccounts = [
  { id: 3, name: "Revolut", kind: "current", broker: "Revolut", asset_group_id: 1, parent_account_id: null, balance_source: "manual", manual_balance: "1000.00" },
  { id: 4, name: "Coffre Voyage", kind: "pocket", broker: "Revolut", asset_group_id: 1, parent_account_id: 3, balance_source: "manual", manual_balance: "300.00" },
];

export const seededGroups = [
  { id: 1, name: "Liquidités", role: "cash", in_net_worth: true, position: 1, color: null, target_pct: null as string | null },
  { id: 2, name: "Épargne", role: "savings", in_net_worth: true, position: 2, color: null, target_pct: null as string | null },
  { id: 3, name: "Bourse", role: "investment", in_net_worth: true, position: 3, color: null, target_pct: null as string | null },
  { id: 4, name: "Épargne salariale", role: "investment", in_net_worth: true, position: 4, color: null, target_pct: null as string | null },
  { id: 5, name: "Retraite", role: "retirement", in_net_worth: true, position: 5, color: null, target_pct: null as string | null },
];

/** Securities accounts' amounts in the mock (value + cash). */
const SECURITIES_AMOUNTS: Record<number, number> = { 1: 2350, 2: 1800 };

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

export const owner = { id: 1, username: "owner", display_name: "Alex", role: "admin", theme: "system", totp_enrolled: true, disabled: false, created_at: "2026-11-01T09:00:00+00:00", last_login_at: "2026-11-27T08:00:00+00:00" };

export const users = [
  owner,
  { id: 2, username: "bob", display_name: "Bob", role: "member", theme: "system", totp_enrolled: true, disabled: false, created_at: "2026-11-10T09:00:00+00:00", last_login_at: null },
];

export const authSessions = {
  web_sessions: [{ created_at: "2026-11-27T08:00:00+00:00", last_seen_at: "2026-11-27T09:55:00+00:00", user_agent: "Firefox", current: true }],
  devices: [{ id: 5, name: "Pixel 9", created_at: "2026-11-20T18:00:00+00:00", last_seen_at: "2026-11-26T19:00:00+00:00" }],
};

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

/** Evolution (ADR 0029): each account gained 1 € a day; the first half is estimated. */
export function balanceHistory(amounts: Map<number, number>, days: number) {
  const points = (amount: number) => Array.from({ length: days + 1 }, (_, index) => {
    const day = new Date(`${TODAY}T00:00:00Z`);
    day.setUTCDate(day.getUTCDate() - (days - index));
    return { date: day.toISOString().slice(0, 10), amount: (amount - (days - index)).toFixed(2), estimated: index < days / 2 };
  });
  const total = [...amounts.values()].reduce((sum, amount) => sum + amount, 0);
  return { net_worth: points(total), incomplete: false, accounts: [...amounts].map(([account_id, amount]) => ({ account_id, points: points(amount) })) };
}

export const performance = {
  start: "2026-07-01",
  series: weekdays("2026-11-26", 3500, 3).map((row) => ({ date: row.date, value: row.value, invested: 3500 })),
  xirr: 0.084,
  twr: 0.061,
  benchmark: { symbol: "^FCHI", return: 0.032 },
  incomplete: false,
};

export const transactions = [
  { id: 1, account_id: 1, instrument_id: 1, kind: "buy", date: "2026-07-01", quantity: "10", unit_price: "100", fees: "1", amount: null, unlock_date: null, note: null },
  { id: 2, account_id: 2, instrument_id: 3, kind: "buy", date: "2026-07-02", quantity: "40", unit_price: "40", fees: "0", amount: null, unlock_date: "2029-06-01", note: null },
  { id: 3, account_id: 1, instrument_id: null, kind: "deposit", date: "2026-06-30", quantity: null, unit_price: null, fees: "0", amount: "3000", unlock_date: null, note: null },
];

/** Import journal (ADR 0024): invented rows, codes and counts only. */
export const importHistory = [
  { id: 12, source: "trade_republic_csv", status: "confirmed", file_name: "transactions.csv", file_size: 2048, period_start: "2026-03-02", period_end: "2026-07-03", account_ids: [1], counts: { total: 11, created: 4, duplicate: 0, ignored: 3, to_review: 2, error: 0 }, error_code: null, created_at: "2026-11-20T09:00:00+00:00", confirmed_at: "2026-11-20T09:01:00+00:00", reverted_at: null, duration_ms: 120 },
  { id: 11, source: "amundi_operations", status: "failed", file_name: "operations.xlsx", file_size: 4096, period_start: "2026-02-01", period_end: "2026-03-01", account_ids: [], counts: { total: 2, created: 0, duplicate: 0, ignored: 0, to_review: 0, error: 0 }, error_code: "negative_holdings", created_at: "2026-11-19T09:00:00+00:00", confirmed_at: null, reverted_at: null, duration_ms: 80 },
];
export const importDetail = { ...importHistory[0], issues: [{ row_number: 11, code: "unknown_type", severity: "warning", resolved: false }, { row_number: 12, code: "unpaired_delivery", severity: "warning", resolved: false }], revertable: true };
export const runHistory = [
  { id: 31, job: "daily_collection", trigger: "schedule", status: "partial", started_at: "2026-11-27T02:00:00+00:00", finished_at: "2026-11-27T02:04:00+00:00", stages: { banks: "failed", prices: "succeeded", purge: "succeeded" } },
  { id: 30, job: "daily_collection", trigger: "manual", status: "success", started_at: "2026-11-26T18:00:00+00:00", finished_at: "2026-11-26T18:03:00+00:00", stages: { banks: "succeeded", prices: "succeeded" } },
];
export const runDetail = {
  ...runHistory[0],
  stages: [
    { stage: "banks", status: "failed", started_at: "2026-11-27T02:00:00+00:00", finished_at: "2026-11-27T02:00:05+00:00", items_ok: 0, items_failed: 1, error_code: null },
    { stage: "prices", status: "succeeded", started_at: "2026-11-27T02:00:05+00:00", finished_at: "2026-11-27T02:03:00+00:00", items_ok: 6, items_failed: 0, error_code: null },
    { stage: "purge", status: "succeeded", started_at: "2026-11-27T02:03:59+00:00", finished_at: "2026-11-27T02:04:00+00:00", items_ok: null, items_failed: null, error_code: null },
  ],
  bank_syncs: [{ institution: "BNP Paribas", status: "consent_expired", accounts_updated: 0, movements_new: 0, movements_duplicate: 0, balance_date: null, http_status: 401, error_code: "consent_expired", consent_days_left: 0 }],
};

export const jobRuns = [
  { id: 2, job: "daily", stage: "benchmark", status: "succeeded", started_at: "2026-11-26T17:31:00Z", finished_at: "2026-11-26T17:31:02Z", detail: { prices_saved: 1 } },
  { id: 1, job: "daily", stage: "prices", status: "failed", started_at: "2026-11-26T17:30:00Z", finished_at: "2026-11-26T17:31:00Z", detail: { prices_saved: 3, errors: { "NEWCO.PA": "no data" } } },
];


const reason = (rule: string, effect: number, text: string) => ({ rule, value: null, threshold: null, effect, text });

export const signals = [
  { instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE", date: TODAY, status: "buy_zone", score: 3, reasons: [
    reason("trend", 1, "Cours au-dessus de la moyenne 200 jours, moyenne 50 jours en hausse"),
    reason("buy_below", 2, "Sous votre seuil d'achat de 115 €"),
    reason("valuation", 0, "Historique de valorisation insuffisant"),
  ] },
  { instrument_id: 3, symbol: "FCPE-SOPRA", name: "FCPE Sopra Steria Actions", date: TODAY, status: "neutral", score: -2, reasons: [
    reason("trend", -1, "Cours sous la moyenne 200 jours, moyenne 50 jours en baisse"),
    reason("concentration", -1, "72 % du portefeuille, au-dessus de la limite de 15 %"),
    reason("locked", 0, "Parts bloquées jusqu'au 2029-06-01"),
  ] },
  { instrument_id: 2, symbol: "SOP.PA", name: "Sopra Steria Group", date: TODAY, status: "sell_zone", score: -2, reasons: [
    reason("trend", -1, "Cours sous la moyenne 200 jours, moyenne 50 jours en baisse"),
    reason("concentration", -1, "72 % du portefeuille, au-dessus de la limite de 15 %"),
  ] },
];

export function holdingDetail(instrumentId: number) {
  const instrument = instruments.find((item) => item.id === instrumentId)!;
  const closes = weekdays("2026-11-26", 100, 0.2);
  return {
    as_of: TODAY,
    instrument: { id: instrument.id, symbol: instrument.symbol, name: instrument.name, kind: instrument.kind, isin: null, sector: instrument.sector, industry: null },
    price_symbol: instrument.kind === "fund" ? "SOP.PA" : instrument.symbol,
    positions: positions.filter((item) => item.instrument_id === instrumentId),
    signal: signals.find((item) => item.instrument_id === instrumentId) ?? null,
    explanation: instrumentId === 1 ? { text: "Airbus est sous votre seuil d'achat de 115 € et sa tendance reste haussière.", date: TODAY, model: "gpt-4o-mini" } : null,
    rule: instrumentId === 1 ? { target_weight_pct: null, buy_below: 115, sell_above: null, stop: null, note: "Renforcer sous 115" } : null,
    events_upcoming: [{ kind: "earnings", date: "2026-12-04", amount: null }],
    prices: closes.map((row, index) => ({ date: row.date, close: row.value, sma50: index >= 49 ? row.value - 2 : null, sma200: null })),
    fundamentals_latest: { date: TODAY, pe: 21.4, dividend_yield: 0.012, high_52w: 140, low_52w: 95 },
  };
}

export const news = [
  { id: 1, url: "https://news.example/airbus", title: "Airbus relève son objectif de livraisons", source: "Les Echos", published_at: "2026-11-27T07:30:00Z", provider: "google_rss", symbol: "AIR.PA" },
  { id: 2, url: "javascript:alert(1)", title: "Sopra Steria signe un contrat public", source: "Zonebourse", published_at: "2026-11-26T15:00:00Z", provider: "yahoo", symbol: "SOP.PA" },
];

/** Home page to-do list (ADR 0025): nothing to do, data collected last evening. */
export const todo = {
  freshness: { collected_at: "2026-11-26T17:50:00+00:00", status: "success", prices_until: "2026-11-26", stale: false, running: false },
  items: [] as Record<string, unknown>[],
};

export const categoryList = [
  { id: 1, name: "Alimentation", is_transfer: false, seed_key: "groceries" },
  { id: 2, name: "Restaurants et cafés", is_transfer: false, seed_key: "restaurants" },
  { id: 14, name: "Virements internes", is_transfer: true, seed_key: "transfers" },
];

export const digest = { text: "Semaine calme : le portefeuille progresse, Airbus passe en zone d'achat.", date: "2026-11-23", model: "gpt-4o-mini" };

export type ApiMock = {
  /** Requests received, as "METHOD path?query". */
  calls: string[];
  /** Requests no mock handled; must stay empty. */
  unmocked: string[];
  bodies: Record<string, unknown[]>;
  override: (method: string, path: string | RegExp, handler: (route: Route) => Promise<void> | void) => void;
};

/** Réglages › Tentatives d'accès (ADR 0031). */
export const intrusions = {
  items: [{ id: 1, address: "203.0.113.7", kind: "no_certificate", label: "Connexion sans téléphone accepté", zone: "edge", count: 3,
    first_at: "2026-11-27T07:00:00+00:00", last_at: "2026-11-27T07:02:00+00:00" }],
  bans: [{ address: "203.0.113.7", until: "2026-11-28T07:02:00+00:00", times: 2 }],
};

/** Revenus et frais (ADR 0027): one Airbus dividend in March, Sopra's FCPE without a charges rate. */
export const income = {
  year: 2026,
  received: { net: "18.00", gross: "25.00", withholding: "7.00", reinvested: "0.00", count: 1 },
  last_12m_net: "18.00", next_12m_net: "18.00",
  months: Array.from({ length: 12 }, (_, index) => ({ month: `2026-${String(index + 1).padStart(2, "0")}`, net: index === 3 ? "18.00" : "0.00", gross: index === 3 ? "25.00" : "0.00" })),
  holdings: [{ account_id: 1, instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE", account: "Trade Republic", invested: "1000.00", value: "1100.00",
    year_net: "18.00", last_12m_net: "18.00", next_12m_net: "18.00", yield_on_cost_pct: "1.80", yield_pct: "1.64" }],
  expected: [{ date: "2027-04-16", account_id: 1, instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE", net: "18.00" }],
  upcoming_events: [{ date: "2027-04-14", kind: "ex_dividend", instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE" }],
  payments: [{ date: "2026-04-16", account_id: 1, instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE", gross: "25.00", tax: "7.00", net: "18.00", reinvested: false }],
};

const noFees = { brokerage: "0.00", transaction_tax: "0.00", withholding: "0.00", account_fees: "0.00", bank_fees: "0.00", total: "0.00" };
export const feesReport = {
  year: 2026,
  paid: { ...noFees, brokerage: "2.00", withholding: "7.00", total: "9.00" },
  accounts: [{ account_id: 1, name: "Trade Republic", ...noFees, brokerage: "2.00", withholding: "7.00", total: "9.00" }],
  funds: [{ instrument_id: 3, symbol: "FCPE-SOPRA", name: "FCPE Sopra Steria Actions", ongoing_charges_pct: null as string | null, value: "1800.00", yearly: null as string | null, incomplete: false }],
  ongoing_charges_yearly: "0.00", missing_charges: [3], ongoing_charges_horizon: { years: 10, amount: "0.00" },
};

export const monthlyReport = {
  month: "2026-10", label: "octobre 2026", start: "2026-10-01", end: "2026-10-31",
  net_worth: { start: "5000.00", end: "5250.00", change: "250.00", incomplete: false, manual_balances: false },
  securities: { start: "4000.00", end: "4150.00", net_invested: "100.00", market_change: "50.00" },
  dividends: { net: "0.00", count: 0, lines: [] },
  fees: { ...noFees, brokerage: "1.00", total: "1.00" },
  cash: { income: "2500.00", spending: "-1900.00", saved: "600.00", savings_rate_pct: "24.00",
    top_spending: [{ name: "Courses", amount: "-450.00", count: 12 }, { name: "Logement", amount: "-900.00", count: 1 }] },
  movers: { up: [{ instrument_id: 1, symbol: "AIR.PA", name: "Airbus SE", change_pct: "4.20" }], down: [] },
};

/** Twelve months of income and spending up to November 2026 (ADR 0030). */
export const flows = Array.from({ length: 12 }, (_, index) => ({
  month: index === 0 ? "2025-12" : `2026-${String(index).padStart(2, "0")}`,
  income: "2500.00", spending: `-${1500 + index * 40}.00`,
}));
export const yearlyReport = {
  ...monthlyReport, year: 2026, label: "2026", start: "2026-01-01", end: "2026-11-27",
  months: [...flows.slice(1), { month: "2026-12", income: "0.00", spending: "0.00" }],
};

/** Assistant (ADR 0028): one earlier conversation; every new question gets this answer. */
export const assistantConversations = [
  { id: 1, title: "Mes dividendes", created_at: "2026-11-20T09:00:00+00:00", updated_at: "2026-11-20T09:01:00+00:00" },
];
export const assistantMessages: Record<number, Record<string, unknown>[]> = {
  1: [
    { id: 1, role: "user", content: "Mes dividendes ?", tools: [], links: [], outcome: null, created_at: "2026-11-20T09:00:00+00:00" },
    { id: 2, role: "assistant", content: "Tu as reçu 18,00 € de dividendes nets en 2026.", tools: ["revenus"],
      links: [{ label: "Revenus et frais", href: "#/income" }], outcome: "ok", created_at: "2026-11-20T09:01:00+00:00" },
  ],
};
export const assistantAnswer = { content: "Ton patrimoine net est de 5 150,00 €.", outcome: "ok" };

export function json(route: Route, body: unknown, status = 200) {
  return route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

export async function mockApi(page: Page): Promise<ApiMock> {
  const calls: string[] = [];
  const unmocked: string[] = [];
  const bodies: Record<string, unknown[]> = {};
  const overrides: { method: string; path: string | RegExp; handler: (route: Route) => Promise<void> | void }[] = [];
  const polls: Record<string, number> = {};
  const conversations = assistantConversations.map((item) => ({ ...item }));
  const conversationMessages: Record<number, Record<string, unknown>[]> = structuredClone(assistantMessages);
  const me = { ...owner };
  const groups = seededGroups.map((group) => ({ ...group }));
  const fees = structuredClone(feesReport);
  const allAccounts: Record<string, unknown>[] = [
    { ...accounts[0], asset_group_id: 3, parent_account_id: null, balance_source: "computed", manual_balance: null },
    { ...accounts[1], asset_group_id: 4, parent_account_id: null, balance_source: "computed", manual_balance: null },
    ...bankAccounts.map((account) => ({ ...account })),
  ];
  // Group totals the way the API computes them: pockets are taken off their parent.
  const accountAmounts = () => {
    const amounts = new Map<number, number>();
    for (const account of allAccounts) {
      const id = account.id as number;
      amounts.set(id, SECURITIES_AMOUNTS[id] ?? Number(account.manual_balance ?? 0));
    }
    for (const account of allAccounts) {
      if (account.parent_account_id) {
        const parent = account.parent_account_id as number;
        amounts.set(parent, (amounts.get(parent) ?? 0) - (amounts.get(account.id as number) ?? 0));
      }
    }
    return amounts;
  };
  const groupTotals = () => {
    const amounts = accountAmounts();
    const totals = groups.map((group) => {
      const members = allAccounts.filter((account) => account.asset_group_id === group.id).map((account) => account.id as number);
      const amount = members.reduce((sum, id) => sum + (amounts.get(id) ?? 0), 0);
      return { id: group.id, name: group.name, role: group.role, in_net_worth: group.in_net_worth, amount: amount.toFixed(2), accounts: members, incomplete: false };
    });
    const netWorth = totals.filter((total) => total.in_net_worth).reduce((sum, total) => sum + Number(total.amount), 0);
    return { groups: totals, net_worth: netWorth.toFixed(2), net_worth_incomplete: false };
  };
  // Write-only secrets (ADR 0023): the mock keeps their state, never a value.
  const secrets: Record<string, { set: boolean; set_at: string | null; hint: string | null; source: "app" | "file" }> = {
    OPENAI_API_KEY: { set: true, set_at: "2026-12-01T08:30:00+00:00", hint: "7Qa9", source: "app" },
    MISTRAL_API_KEY: { set: false, set_at: null, hint: null, source: "app" },
  };
  await page.clock.setFixedTime(new Date(`${TODAY}T10:00:00+01:00`));
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    calls.push(`${method} ${path}${url.search}`);
    // Multipart uploads (imports) are not JSON: tests read them with request.postData().
    const isJson = (request.headers()["content-type"] ?? "").includes("application/json");
    if (request.postData() && isJson) (bodies[`${method} ${path}`] ??= []).push(request.postDataJSON());
    const override = overrides.find((item) => item.method === method && (typeof item.path === "string" ? item.path === path : item.path.test(path)));
    if (override) return override.handler(route);
    if (method === "GET" && path === "/api/portfolio") return json(route, { ...portfolio, ...groupTotals() });
    if (method === "GET" && path === "/api/groups") return json(route, groups);
    if (method === "POST" && path === "/api/groups") {
      const group = { id: groups.length + 10, position: groups.length + 1, color: null, in_net_worth: true, ...request.postDataJSON() };
      groups.push(group);
      return json(route, group, 201);
    }
    const groupPath = /^\/api\/groups\/(\d+)$/.exec(path);
    if (method === "PATCH" && groupPath) {
      const group = groups.find((item) => item.id === Number(groupPath[1]));
      return json(route, Object.assign(group ?? {}, request.postDataJSON()));
    }
    if (method === "DELETE" && groupPath) {
      if (allAccounts.some((account) => account.asset_group_id === Number(groupPath[1]))) {
        return json(route, { detail: "Déplacez d'abord les comptes de ce regroupement." }, 409);
      }
      groups.splice(groups.findIndex((item) => item.id === Number(groupPath[1])), 1);
      return route.fulfill({ status: 204 });
    }
    const accountPath = /^\/api\/accounts\/(\d+)$/.exec(path);
    if (method === "PATCH" && accountPath) {
      const account = allAccounts.find((item) => item.id === Number(accountPath[1]));
      return json(route, Object.assign(account ?? {}, request.postDataJSON()));
    }
    if (method === "GET" && path === "/api/portfolio/performance") return json(route, performance);
    if (method === "GET" && path === "/api/accounts") return json(route, allAccounts);
    if (method === "GET" && path === "/api/accounts/balances") {
      const amounts = accountAmounts();
      return json(route, allAccounts.map((account) => ({
        account_id: account.id, amount: (amounts.get(account.id as number) ?? 0).toFixed(2),
        source: account.balance_source ?? "computed", reported_on: account.balance_source === "reported" ? "2026-11-26" : null,
      })));
    }
    if (method === "GET" && path === "/api/accounts/history") return json(route, balanceHistory(accountAmounts(), Number(url.searchParams.get("days") ?? 120)));
    if (method === "POST" && path === "/api/collection/banks") return json(route, { task_id: "banks-1" }, 202);
    if (method === "GET" && path === "/api/banking/connections") return json(route, []);
    if (method === "GET" && path === "/api/banking/institutions") {
      const country = url.searchParams.get("country") ?? "FR";
      return json(route, { countries: ["FR", "LT"], source: "enable_banking", banks: [{ name: "BNP Paribas", country }, { name: "Revolut", country }] });
    }
    if (method === "GET" && path === "/api/cash-movements") return json(route, []);
    if (method === "GET" && path === "/api/cash-movements/summary") return json(route, { month: TODAY.slice(0, 7), income: "0.00", spending: "0.00", categories: [] });
    if (method === "GET" && path === "/api/cash-movements/trend") return json(route, []);
    if (method === "GET" && path === "/api/cash-movements/recurring") return json(route, []);
    if (method === "POST" && path === "/api/cash-movements/search") return json(route, []);
    if (method === "GET" && path === "/api/categories") return json(route, categoryList);
    if (method === "GET" && path === "/api/todo") return json(route, todo);
    if (method === "GET" && path === "/api/assistant/status") return json(route, { enabled: true, retention_days: 30 });
    if (method === "GET" && path === "/api/assistant/conversations") return json(route, conversations);
    if (method === "POST" && path === "/api/assistant/conversations") {
      const created = { id: conversations.length + 1, title: (request.postDataJSON() as { question: string }).question,
        created_at: "2026-11-27T09:00:00+00:00", updated_at: "2026-11-27T09:00:00+00:00" };
      conversations.unshift(created);
      conversationMessages[created.id] = [];
      return json(route, created, 201);
    }
    const conversationPath = /^\/api\/assistant\/conversations\/(\d+)$/.exec(path);
    if (method === "GET" && conversationPath) {
      const found = conversations.find((item) => item.id === Number(conversationPath[1]));
      return found ? json(route, { ...found, messages: conversationMessages[found.id] ?? [] }) : json(route, { detail: "Conversation introuvable." }, 404);
    }
    if (method === "DELETE" && conversationPath) {
      conversations.splice(conversations.findIndex((item) => item.id === Number(conversationPath[1])), 1);
      return route.fulfill({ status: 204 });
    }
    const askPath = /^\/api\/assistant\/conversations\/(\d+)\/messages$/.exec(path);
    if (method === "POST" && askPath) {
      const id = Number(askPath[1]);
      const asked = (request.postDataJSON() as { question: string }).question;
      const answer = { id: 1000 + (conversationMessages[id]?.length ?? 0), role: "assistant", content: assistantAnswer.content,
        tools: ["portefeuille"], links: [{ label: "Placements", href: "#/portfolio" }], outcome: assistantAnswer.outcome, created_at: "2026-11-27T09:00:05+00:00" };
      (conversationMessages[id] ??= []).push(
        { id: 900 + conversationMessages[id].length, role: "user", content: asked, tools: [], links: [], outcome: null, created_at: "2026-11-27T09:00:00+00:00" }, answer);
      const events = [{ type: "step", tool: "portefeuille", label: "le portefeuille" }, { type: "answer", message: answer }];
      return route.fulfill({ status: 200, contentType: "text/event-stream", body: events.map((event) => `data: ${JSON.stringify(event)}\n\n`).join("") });
    }
    if (method === "GET" && path === "/api/push/subscriptions") return json(route, { devices: 0 });
    if (method === "GET" && path === "/api/signals") return json(route, signals);
    if (method === "GET" && path === "/api/portfolio/digest") return json(route, digest);
    if (method === "GET" && path === "/api/news") {
      const id = url.searchParams.get("instrument_id");
      if (!id) return json(route, news);
      const known = instruments.some((item) => item.id === Number(id));
      const symbol = known ? holdingDetail(Number(id)).price_symbol : null;
      return json(route, news.filter((item) => item.symbol === symbol));
    }
    const holding = /^\/api\/holdings\/(\d+)$/.exec(path);
    if (method === "GET" && holding) {
      const id = Number(holding[1]);
      return instruments.some((item) => item.id === id) ? json(route, holdingDetail(id)) : json(route, { detail: "Valeur introuvable." }, 404);
    }
    const rule = /^\/api\/holdings\/(\d+)\/rule$/.exec(path);
    if (method === "PUT" && rule) return json(route, { ...holdingDetail(Number(rule[1])), rule: request.postDataJSON() });
    if (method === "POST" && path === "/api/accounts") {
      const body = request.postDataJSON() as Record<string, unknown>;
      const parent = allAccounts.find((item) => item.id === body.parent_account_id);
      const account = { id: 9, asset_group_id: parent?.asset_group_id ?? 1, parent_account_id: null, balance_source: "computed", manual_balance: null, ...body };
      allAccounts.push(account);
      return json(route, account, 201);
    }
    if (method === "GET" && path === "/api/instruments") return json(route, instruments);
    const instrumentPath = /^\/api\/instruments\/(\d+)$/.exec(path);
    if (method === "PATCH" && instrumentPath) {
      const rate = (request.postDataJSON() as { ongoing_charges_pct: string | null }).ongoing_charges_pct;
      const fund = fees.funds.find((item) => item.instrument_id === Number(instrumentPath[1]));
      if (fund) {
        fund.ongoing_charges_pct = rate;
        fund.yearly = rate === null ? null : (Number(fund.value) * Number(rate) / 100).toFixed(2);
        fees.ongoing_charges_yearly = fund.yearly ?? "0.00";
        fees.ongoing_charges_horizon.amount = (Number(fees.ongoing_charges_yearly) * 10).toFixed(2);
        fees.missing_charges = rate === null ? [fund.instrument_id] : [];
      }
      return json(route, { ...instruments.find((item) => item.id === Number(instrumentPath[1])), ongoing_charges_pct: rate });
    }
    if (method === "GET" && path === "/api/income") return json(route, income);
    if (method === "GET" && path === "/api/fees") return json(route, fees);
    if (method === "GET" && path === "/api/reports/yearly") return json(route, { ...yearlyReport, year: Number(url.searchParams.get("year")), label: url.searchParams.get("year") });
    if (method === "GET" && path === "/api/reports/monthly") return json(route, { ...monthlyReport, month: url.searchParams.get("month") ?? monthlyReport.month });
    if (method === "GET" && path === "/api/portfolio/allocation") {
      const contribution = Number(url.searchParams.get("contribution") ?? 0);
      const totals = groupTotals();
      const counted = totals.groups.filter((group) => group.in_net_worth && (group.accounts.length > 0 || groups.find((item) => item.id === group.id)?.target_pct != null));
      const total = Number(totals.net_worth);
      const after = total + contribution;
      const lines = counted.map((group) => {
        const target = groups.find((item) => item.id === group.id)?.target_pct ?? null;
        const amount = Number(group.amount);
        const goal = target === null ? null : after * Number(target) / 100;
        return { group_id: group.id, name: group.name, amount: group.amount, current_pct: total ? (amount * 100 / total).toFixed(2) : null,
          target_pct: target, gap_pct: target === null || !total ? null : (amount * 100 / total - Number(target)).toFixed(2),
          rebalance: goal === null ? null : (goal - amount).toFixed(2), missing: goal === null ? 0 : Math.max(goal - amount, 0), incomplete: false };
      });
      const missing = lines.reduce((sum, line) => sum + line.missing, 0);
      const share = contribution > 0 && missing > 0 ? Math.min(contribution / missing, 1) : 0;
      const shaped = lines.map(({ missing: gap, ...line }) => ({ ...line, contribution: (gap * share).toFixed(2) }));
      const spent = shaped.reduce((sum, line) => sum + Number(line.contribution), 0);
      const targetSum = shaped.reduce((sum, line) => sum + Number(line.target_pct ?? 0), 0);
      return json(route, { as_of: TODAY, total: total.toFixed(2), contribution: contribution.toFixed(2), target_sum_pct: targetSum.toFixed(2),
        unallocated: (contribution - spent).toFixed(2), incomplete: false, groups: shaped });
    }
    if (method === "GET" && path === "/api/instruments/search") return json(route, [{ symbol: "SAN.PA", name: "Sanofi", exchange: "PAR", kind: "share" }]);
    if (method === "POST" && path === "/api/instruments") return json(route, { id: 7, isin: null, sector: null, industry: null, tracks_instrument_id: null, ...request.postDataJSON() }, 201);
    if (method === "GET" && /^\/api\/instruments\/\d+\/nav$/.test(path)) return json(route, [{ date: "2026-11-02", nav: "44.10" }]);
    if (method === "POST" && /^\/api\/instruments\/\d+\/nav$/.test(path)) return json(route, request.postDataJSON(), 201);
    if (method === "GET" && path === "/api/transactions") return json(route, transactions);
    if (method === "POST" && path === "/api/transactions") return json(route, { id: 99, ...request.postDataJSON() }, 201);
    if (method === "PATCH" && /^\/api\/transactions\/\d+$/.test(path)) return json(route, { id: 1, ...request.postDataJSON() });
    if (method === "DELETE" && /^\/api\/transactions\/\d+$/.test(path)) return route.fulfill({ status: 204 });
    if (method === "GET" && path === "/api/auth/me") return json(route, me);
    if (method === "GET" && path === "/api/auth/setup") return json(route, { needed: false });
    if (method === "POST" && path === "/api/auth/logout") return route.fulfill({ status: 204 });
    if (method === "GET" && path === "/api/auth/sessions") return json(route, authSessions);
    if (method === "GET" && path === "/api/pairing/console") return json(route, { allowed: true, reason: null, hosts: ["mpp.home.lan"] });
    if (method === "GET" && path === "/api/security/intrusions") return json(route, intrusions);
    if (method === "POST" && path === "/api/security/bans/lift") return route.fulfill({ status: 204 });
    if (method === "DELETE" && /^\/api\/auth\/devices\/\d+$/.test(path)) return route.fulfill({ status: 204 });
    if (method === "GET" && path === "/api/users") return json(route, users);
    if (method === "PATCH" && path === "/api/auth/me") return json(route, Object.assign(me, request.postDataJSON()));
    if (method === "GET" && path === "/api/collection/runs") return json(route, jobRuns);
    if (method === "GET" && path === "/api/imports") return json(route, importHistory);
    if (method === "GET" && /^\/api\/imports\/\d+$/.test(path)) return json(route, importDetail);
    if (method === "POST" && /^\/api\/imports\/\d+\/revert$/.test(path)) return route.fulfill({ status: 204 });
    if (method === "GET" && path === "/api/runs") return json(route, runHistory);
    if (method === "GET" && /^\/api\/runs\/\d+$/.test(path)) return json(route, runDetail);
    if (method === "POST" && path === "/api/collection/run") return json(route, { task_id: "collect-1" }, 202);
    const poll = /^\/api\/collection\/run\/(.+)$/.exec(path);
    if (method === "GET" && poll) {
      polls[poll[1]] = (polls[poll[1]] ?? 0) + 1;
      if (polls[poll[1]] === 1) return json(route, { status: "running", result: null, error: null });
      return json(route, { status: "succeeded", error: null, result: { success: true, stages: {} } });
    }
    const secretPut = /^\/api\/settings\/([A-Z_]+)$/.exec(path);
    if (method === "PUT" && secretPut && secretPut[1] in secrets) {
      const value = (request.postDataJSON() as { value: string | null }).value;
      secrets[secretPut[1]] = value
        ? { set: true, set_at: "2026-12-19T09:00:00+00:00", hint: value.length >= 16 ? value.slice(-4) : null, source: "app" }
        : { set: false, set_at: null, hint: null, source: "app" };
      return route.fulfill({ status: 204 });
    }
    if (method === "POST" && path === "/api/settings/test") {
      return json(route, { provider: "llm", success: true, message: "Selected language model connection succeeded." });
    }
    if (method === "GET" && path === "/api/settings") {
      return json(route, { settings: [
        { key: "SIGNAL_DRAWDOWN", label: "Baisse depuis le plus haut", group: "Signaux", kind: "decimal", unit: "percent", value: 0.2, default: 0.2, minimum: 0.05, maximum: 0.8, options: [], configured: true, restart_required: false, description: "" },
        { key: "LLM_PROVIDER", label: "Fournisseur", group: "Intelligence artificielle", kind: "choice", value: "openai", default: "openai", options: ["openai", "mistral", "ollama"], configured: true, restart_required: false, description: "" },
        { key: "OPENAI_MODEL", label: "Modèle OpenAI", group: "Intelligence artificielle", kind: "string", value: "gpt-4o-mini", default: "gpt-4o-mini", options: [], configured: true, restart_required: false, description: "", shown_when: { LLM_PROVIDER: "openai" } },
        { key: "OPENAI_API_KEY", label: "Clé d'API OpenAI", group: "Intelligence artificielle", kind: "secret", configured: secrets.OPENAI_API_KEY.set, ...secrets.OPENAI_API_KEY, restart_required: false, description: "", options: [], shown_when: { LLM_PROVIDER: "openai" } },
        { key: "MISTRAL_API_KEY", label: "Clé d'API Mistral", group: "Intelligence artificielle", kind: "secret", configured: secrets.MISTRAL_API_KEY.set, ...secrets.MISTRAL_API_KEY, restart_required: false, description: "", options: [], shown_when: { LLM_PROVIDER: "mistral" } },
        { key: "MISTRAL_MODEL", label: "Modèle Mistral", group: "Intelligence artificielle", kind: "string", value: "mistral-small-latest", default: "mistral-small-latest", options: [], configured: true, restart_required: false, description: "", shown_when: { LLM_PROVIDER: "mistral" } },
        { key: "LLM_MODEL_ASSISTANT", label: "Modèle de l'assistant", group: "Intelligence artificielle", kind: "string", optional: true, value: "", default: "", options: [], configured: true, restart_required: false, description: "Laissez vide pour utiliser le modèle du fournisseur." },
        { key: "ASSISTANT_RETENTION_DAYS", label: "Conservation des conversations", group: "Assistant", kind: "integer", unit: "days", value: 30, default: 30, minimum: 1, maximum: 365, options: [], configured: true, restart_required: false, description: "" },
        { key: "DATA_ENCRYPTION_KEY", label: "Clé de chiffrement des données", group: "Sécurité", kind: "status", options: [], configured: true, restart_required: true, description: "" },
      ] });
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
    await saveCoverage(page);
  }, { auto: true }],
});

export { expect };

/** The page must never scroll horizontally (mobile layout check). */
export async function expectNoHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "page is wider than the viewport").toBeLessThanOrEqual(1);
}
