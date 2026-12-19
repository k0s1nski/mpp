/** Decimal values arrive as strings from the API (exact money); null when unknown. */
export type Dec = string | null;

export type AccountKind = "cto" | "pea" | "employee_savings" | "current" | "savings" | "pocket";
export type EmployeeSavingsPlan = "pee" | "peg" | "pereco";
export type Account = {
  id: number;
  name: string;
  kind: AccountKind;
  broker: string;
  plan?: EmployeeSavingsPlan | null;
  currency?: string;
  /** Only the masked IBAN is ever sent to the page. */
  iban_masked?: string | null;
  asset_group_id?: number | null;
  /** Pockets: the account they are carved out of. */
  parent_account_id?: number | null;
  balance_source?: "computed" | "reported" | "manual";
  manual_balance?: Dec | null;
};

/** Accounts that hold securities ledgers (transactions, positions). */
export const SECURITIES_ACCOUNT_KINDS: AccountKind[] = ["cto", "pea", "employee_savings"];

export type GroupRole = "cash" | "savings" | "investment" | "retirement" | "other";
export type AssetGroup = { id: number; name: string; role: GroupRole; in_net_worth: boolean; position: number; color: string | null };
export type GroupTotal = { id: number; name: string; role: GroupRole; in_net_worth: boolean; amount: Dec; accounts: number[]; incomplete: boolean };

export const groupRoleLabels: Record<GroupRole, string> = {
  cash: "Liquidités",
  savings: "Épargne",
  investment: "Placements",
  retirement: "Retraite",
  other: "Autre",
};

export type Instrument = {
  id: number;
  symbol: string;
  name: string;
  isin: string | null;
  kind: "share" | "fund";
  sector: string | null;
  industry: string | null;
  tracks_instrument_id: number | null;
};

export type SymbolMatch = { symbol: string; name: string; exchange: string; kind: string };

export type TransactionKind = "buy" | "sell" | "dividend" | "fee" | "deposit" | "withdrawal";
export type Transaction = {
  id: number;
  account_id: number;
  instrument_id: number | null;
  kind: TransactionKind;
  date: string;
  quantity: Dec;
  unit_price: Dec;
  fees: Dec;
  amount: Dec;
  unlock_date: string | null;
  note: string | null;
};

export type Position = {
  account_id: number;
  instrument_id: number;
  symbol: string;
  name: string;
  kind: "share" | "fund";
  group: string;
  quantity: Dec;
  locked_quantity: Dec;
  next_unlock: string | null;
  pmp: Dec;
  invested: Dec;
  price: Dec;
  price_date: string | null;
  value: Dec;
  value_is_estimate: boolean;
  unrealised: Dec;
  realised: Dec;
  dividends: Dec;
  fees: Dec;
  tax_if_sold: Dec;
  net_if_sold: Dec;
  tax_note: string | null;
  missing: "no_price" | "no_nav" | null;
};

export type Totals = { value: Dec; invested: Dec; unrealised: Dec; realised: Dec; dividends: Dec; incomplete: boolean };
export type AccountSummary = Account & Totals & { cash: Dec };

export type Portfolio = {
  as_of: string;
  positions: Position[];
  accounts: AccountSummary[];
  exposure: { group: string; name: string; weight_pct: Dec }[];
  totals: Totals;
  groups?: GroupTotal[];
  net_worth?: Dec;
  net_worth_incomplete?: boolean;
};

export type Performance = {
  start: string | null;
  series: { date: string; value: number; invested: number }[];
  xirr: number | null;
  twr: number | null;
  benchmark: { symbol: string; return: number | null };
  /** A held position has no price yet: returns cover the priced holdings only. */
  incomplete: boolean;
};

export type JobRun = {
  id: number;
  job: string;
  stage: string;
  status: "running" | "succeeded" | "failed";
  started_at: string;
  finished_at: string | null;
  detail: { prices_saved?: number; errors?: Record<string, string>; error?: string } & Record<string, unknown>;
};

export type BackgroundTask = { task_id: string; status: string; error?: string | null; result?: unknown };

export const successfulTaskStatuses = ["succeeded"];
export const failedTaskStatuses = ["failed"];

export function isTaskFinished(task: BackgroundTask | null): boolean {
  const status = task?.status?.toLowerCase() ?? "";
  return successfulTaskStatuses.includes(status) || failedTaskStatuses.includes(status);
}

type ExplanationStageDetail = { explanations?: number; missing?: number; digest?: boolean };

/** The outcome of a forced regeneration (POST /api/collection/explanations), in French. */
export function describeRegeneration(task: BackgroundTask, scope: "holding" | "portfolio"): { kind: "success" | "error"; message: string } {
  const result = task.result as { stages?: Record<string, { detail?: ExplanationStageDetail }> } | null | undefined;
  const detail = result?.stages?.explanations?.detail ?? {};
  const written = detail.explanations ?? 0;
  const missing = detail.missing ?? 0;
  const kept = "Le texte précédent est conservé. Vérifiez le modèle d'IA dans Réglages ; un texte qui cite un chiffre absent des données est aussi rejeté.";
  if (scope === "holding") {
    if (written > 0) return { kind: "success", message: "Explication régénérée." };
    if (missing === 0) return { kind: "error", message: "Cette valeur n'est plus détenue : il n'y a pas d'explication à rédiger." };
    return { kind: "error", message: `L'explication n'a pas pu être rédigée. ${kept}` };
  }
  if (written === 0 && !detail.digest) {
    return { kind: "error", message: `Aucun texte n'a pu être rédigé. ${kept.replace("Le texte précédent est conservé", "Les textes précédents sont conservés")}` };
  }
  const explanations = written === 1 ? "1 explication" : `${written} explications`;
  const done = written === 0 ? "Résumé de la semaine régénéré."
    : detail.digest ? `${explanations} et le résumé de la semaine régénérés.`
    : `${explanations} ${written === 1 ? "régénérée" : "régénérées"}.`;
  const failures = [missing > 0 ? `${missing} explication${missing > 1 ? "s" : ""}` : "", detail.digest ? "" : "le résumé de la semaine"].filter(Boolean);
  const notDone = failures.length ? ` Non rédigé : ${failures.join(" et ")} (les textes précédents sont conservés).` : "";
  return { kind: failures.length ? "error" : "success", message: `${done}${notDone}` };
}

export function isTaskRunning(task: BackgroundTask | null): boolean {
  return Boolean(task?.task_id) && !isTaskFinished(task);
}

export type Role = "admin" | "member" | "viewer";
export type AuthUser = {
  id: number; username: string; display_name: string; role: Role; theme: string;
  totp_enrolled: boolean; disabled: boolean; created_at: string | null; last_login_at: string | null;
};

/** An API refusal; ``code`` is set for authentication errors ({detail: {code, message}}). */
export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code: string | null, readonly detail: unknown = null) {
    super(message);
  }
}

/** Fired when the session ended (401 outside /api/auth/): the app shows the login screen. */
export const UNAUTHENTICATED_EVENT = "mpp:unauthenticated";

function errorDetail(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string") {
    return (detail as { message: string }).message;
  }
  // FastAPI validation errors arrive as a list of {loc, msg}.
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => (item as { msg?: string }).msg ?? "Valeur invalide").join("; ");
  }
  if (status === 403) return "Le serveur a refusé la requête depuis cette adresse. Vérifiez TRUSTED_SETTINGS_ORIGINS.";
  return `Le serveur a renvoyé une erreur (${status}).`;
}

function errorCode(body: unknown): string | null {
  const detail = (body as { detail?: unknown } | null)?.detail;
  const code = detail && typeof detail === "object" ? (detail as { code?: unknown }).code : null;
  return typeof code === "string" ? code : null;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      // A FormData body sets its own multipart Content-Type (file uploads).
      headers: init?.body instanceof FormData ? { ...init?.headers } : { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("Le serveur est injoignable. Vérifiez que l'API tourne.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    if (response.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event(UNAUTHENTICATED_EVENT));
    throw new ApiError(errorDetail(body, response.status), response.status, errorCode(body),
      (body as { detail?: unknown } | null)?.detail ?? null);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

export const transactionLabels: Record<TransactionKind, string> = {
  buy: "Achat",
  sell: "Vente",
  dividend: "Dividende",
  fee: "Frais",
  deposit: "Dépôt",
  withdrawal: "Retrait",
};

export const accountKindLabels: Record<AccountKind, string> = {
  cto: "Compte-titres (CTO)",
  pea: "PEA",
  employee_savings: "Épargne salariale",
  current: "Compte courant",
  savings: "Livret d'épargne",
  pocket: "Poche",
};

export type SignalStatus = "buy_zone" | "sell_zone" | "neutral";
export type Reason = { rule: string; value: number | string | null; threshold: number | string | null; effect: number; text: string };
export type SignalItem = {
  instrument_id: number;
  symbol: string;
  name: string;
  date: string;
  status: SignalStatus;
  score: number;
  reasons: Reason[];
};

export const statusLabels: Record<SignalStatus, string> = {
  buy_zone: "Zone d'achat",
  sell_zone: "Zone de vente",
  neutral: "Rien à faire",
};

export const statusOrder: Record<SignalStatus, number> = { buy_zone: 0, sell_zone: 1, neutral: 2 };

export function sortSignals(items: SignalItem[]): SignalItem[] {
  return [...items].sort((a, b) => statusOrder[a.status] - statusOrder[b.status] || Math.abs(b.score) - Math.abs(a.score) || a.symbol.localeCompare(b.symbol));
}

export type HoldingRule = { target_weight_pct: number | null; buy_below: number | null; sell_above: number | null; stop: number | null; note: string | null };

export type HoldingDetail = {
  as_of: string;
  instrument: { id: number; symbol: string; name: string; kind: "share" | "fund"; isin: string | null; sector: string | null; industry: string | null };
  price_symbol: string;
  positions: Position[];
  signal: SignalItem | null;
  explanation: GeneratedText | null;
  rule: HoldingRule | null;
  events_upcoming: { kind: string; date: string; amount: number | null }[];
  prices: { date: string; close: number; sma50: number | null; sma200: number | null }[];
  fundamentals_latest: { date: string; pe: number | null; dividend_yield: number | null; high_52w: number | null; low_52w: number | null } | null;
};

export const eventLabels: Record<string, string> = {
  earnings: "Résultats",
  ex_dividend: "Détachement du dividende",
  dividend_payment: "Paiement du dividende",
};

export type NewsArticle = { id: number; url: string; title: string; source: string | null; published_at: string | null; provider: string; symbol: string };
export type GeneratedText = { text: string; date: string; model: string };

/** GET /api/accounts/balances: each account's amount and where it comes from. */
export type AccountBalance = { account_id: number; amount: Dec; source: "computed" | "reported" | "manual"; reported_on: string | null };
export type BankChoice = { name: string; country: string };
/** GET /api/banking/institutions: Enable Banking's list for a country, or the known banks when it cannot be reached. */
export type BankList = { countries: string[]; source: "enable_banking" | "known"; error_code?: string; banks: BankChoice[] };
export type BankConnection = {
  id: number; institution_id: number; institution: string; status: "active" | "expired" | "revoked" | "error";
  valid_until: string | null; days_left: number | null; last_success_at: string | null; last_error_code: string | null;
  accounts: { id: number; name: string; kind: AccountKind; iban_masked: string | null }[];
};
export type CashMovementKind = "card" | "transfer" | "direct_debit" | "interest" | "fee" | "top_up" | "other";
export type CashMovement = {
  id: number; account_id: number; booking_date: string; amount: string; currency: string; label: string;
  counterparty: string | null; kind: CashMovementKind; category_id: number | null;
  /** auto: keyword or card code; rule: learned from a choice; user: chosen by hand (ADR 0025). */
  category_source?: "auto" | "rule" | "user" | null; source: string;
};
export type Category = { id: number; name: string; is_transfer: boolean; seed_key: string | null };
export type CategorySummary = {
  month: string; income: string; spending: string;
  categories: { category_id: number | null; name: string | null; is_transfer: boolean; amount: string; count: number }[];
};

/** Home page to-do list and data freshness (ADR 0025). */
export type TodoItem = {
  code: string; severity: "alert" | "warn" | "info"; title: string; detail: string; href: string; action: string;
};
export type Freshness = { collected_at: string | null; status: string | null; prices_until: string | null; stale: boolean; running: boolean };
export type Todo = { freshness: Freshness; items: TodoItem[] };
export const cashKindLabels: Record<CashMovementKind, string> = {
  card: "Carte", transfer: "Virement", direct_debit: "Prélèvement", interest: "Intérêts", fee: "Frais", top_up: "Rechargement", other: "Autre",
};
/** Accounts with a cash ledger (bank accounts and pockets). */
export const CASH_ACCOUNT_KINDS: AccountKind[] = ["current", "savings", "pocket"];
