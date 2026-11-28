export type Lot = {
  id: number;
  purchase_date: string;
  purchase_price: number;
  quantity: number;
  invested_amount: number;
};

export type Position = {
  stock_id: number;
  ticker: string;
  name: string;
  currency: string;
  quantity: number;
  invested_amount: number;
  average_cost_per_share: number;
  current_price: number | null;
  current_price_date: string | null;
  current_value: number | null;
  gain_loss: number | null;
  gain_loss_percent: number | null;
  daily_change: number | null;
  daily_change_percent: number | null;
  weight_percent: number | null;
  lots: Lot[];
};

export type Portfolio = {
  base_currency: string;
  totals: {
    invested_amount: number | null;
    current_value: number | null;
    gain_loss: number | null;
    gain_loss_percent: number | null;
    daily_change: number | null;
    daily_change_percent: number | null;
  };
  currency_totals: Record<string, { invested_amount: number; current_value: number | null; gain_loss: number | null }>;
  positions: Position[];
  requires_fx_conversion: boolean;
};

export type Performance = {
  currency: string;
  points: { date: string; value: number; invested_amount: number }[];
  requires_fx_conversion: boolean;
};

export type StockValue = {
  id: number;
  stock_id: number;
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  adjusted_close: number | null;
  volume: number;
  currency: string;
  provider: string;
};

export type ReportArticle = {
  id: number;
  title: string;
  description: string | null;
  url: string | null;
  source: string | null;
  published_at: string | null;
  sentiment_score: number | null;
};

export type NewsReport = {
  scope_key: string;
  scope_label: string;
  title: string;
  article_count: number;
  status: string;
  articles: ReportArticle[];
};

export type NewsReports = {
  report_date: string;
  stock_reports: NewsReport[];
  industry_reports: NewsReport[];
};

export type SearchArticle = {
  id?: string;
  title: string;
  url?: string;
  description?: string;
  published_at?: string;
  source?: string;
};

export type StockMatch = {
  symbol: string;
  name: string;
  exchange: string;
  currency: string;
  region: string;
};

export type CollectionResult = {
  prices?: { stocks_processed?: number; rows_saved?: number };
  news_sync?: boolean;
  summaries?: { generated?: number } | null;
};

export type BackgroundTask = {
  task_id: string;
  status: string;
  message?: string;
  error?: string | null;
  result?: CollectionResult | null;
};

export const successfulTaskStatuses = ["success", "succeeded", "completed", "complete", "done"];
export const failedTaskStatuses = ["failed", "failure", "error"];

export function isTaskFinished(task: BackgroundTask | null): boolean {
  const status = task?.status.toLowerCase() ?? "";
  return successfulTaskStatuses.includes(status) || failedTaskStatuses.includes(status);
}

export function isTaskRunning(task: BackgroundTask | null): boolean {
  return Boolean(task?.task_id) && !isTaskFinished(task);
}

function errorDetail(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return detail;
  // FastAPI validation errors arrive as a list of {loc, msg}.
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => (item as { msg?: string }).msg ?? "Invalid value").join("; ");
  }
  if (status === 403) return "The server refused the request from this page's address. Check TRUSTED_SETTINGS_ORIGINS.";
  if (status === 409) return "A run is already in progress.";
  return `The server returned an error (${status}).`;
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
  } catch {
    throw new Error("The backend is unreachable. Check that the API is running.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(errorDetail(body, response.status));
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}
