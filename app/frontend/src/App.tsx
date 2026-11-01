import { useEffect, useMemo, useState, type FormEvent } from "react";
import SettingsPage from "./SettingsPage";

type Lot = {
  id: number;
  purchase_date: string;
  purchase_price: number;
  quantity: number;
  invested_amount: number;
};

type Position = {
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

type Portfolio = {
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

type Performance = {
  currency: string;
  points: { date: string; value: number; invested_amount: number }[];
  requires_fx_conversion: boolean;
};

type PositionForm = {
  ticker: string;
  buying_date: string;
  buying_price_per_share: string;
  exchange: string;
  quantity: string;
  invested_amount: string;
  currency: string;
};

type StockMatch = {
  symbol: string;
  name: string;
  exchange: string;
  currency: string;
  region: string;
};

type CollectionTask = {
  task_id: string;
  status: string;
  message?: string;
  error?: string;
  result?: CollectionResult | null;
};

type CollectionResult = {
  prices?: {
    stocks_processed?: number;
    rows_saved?: number;
  };
  news_sync?: boolean;
  summaries?: {
    generated?: number;
  } | null;
};

const successfulCollectionStatuses = ["success", "succeeded", "completed", "complete", "done"];
const failedCollectionStatuses = ["failed", "failure", "error"];
const terminalCollectionStatuses = [...successfulCollectionStatuses, ...failedCollectionStatuses];

const emptyForm = (): PositionForm => ({
  ticker: "",
  buying_date: new Date().toISOString().slice(0, 10),
  buying_price_per_share: "",
  exchange: "",
  quantity: "",
  invested_amount: "",
  currency: "EUR",
});

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function money(value: number | null, currency: string): string {
  if (value === null || !Number.isFinite(value)) return "—";
  return new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: 2 }).format(value);
}

function compactNumber(value: number): string {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 6 }).format(value);
}

function collectionSuccessMessage(task: CollectionTask): string {
  const result = task.result;
  const details: string[] = [];
  const prices = result?.prices;
  const summaries = result?.summaries;
  if (Number.isFinite(prices?.stocks_processed)) {
    details.push(`${prices!.stocks_processed} ${prices!.stocks_processed === 1 ? "holding" : "holdings"} processed`);
  }
  if (Number.isFinite(prices?.rows_saved)) {
    details.push(`${prices!.rows_saved} ${prices!.rows_saved === 1 ? "price row" : "price rows"} saved`);
  }
  if (Number.isFinite(summaries?.generated)) {
    details.push(`${summaries!.generated} ${summaries!.generated === 1 ? "summary" : "summaries"} generated`);
  }
  if (result?.news_sync === true) details.push("date-wide news synced");
  if (result?.news_sync === false) details.push("date-wide news sync reported incomplete");
  return details.length ? `Collection succeeded · ${details.join(" · ")}` : "Collection finished successfully.";
}

function PerformanceChart({ data }: { data: Performance }) {
  if (data.requires_fx_conversion) {
    return <div className="chart-empty">Performance history needs currency conversion for this wallet.</div>;
  }
  if (data.points.length < 2) {
    return <div className="chart-empty">Price history will appear here after daily collection.</div>;
  }

  const width = 760;
  const height = 220;
  const values = data.points.map((point) => point.value);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const spread = high - low || 1;
  const points = data.points.map((point, index) => {
    const x = (index / (data.points.length - 1)) * width;
    const y = height - ((point.value - low) / spread) * (height - 18) - 9;
    return `${x},${y}`;
  });
  const last = data.points[data.points.length - 1];

  return (
    <>
      <div className="chart-summary">
        <strong>{money(last.value, data.currency)}</strong>
        <span>{data.points.length} market days</span>
      </div>
      <svg className="performance-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Portfolio value over time">
        <defs>
          <linearGradient id="chart-fill" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity=".25" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <polyline points={`0,${height} ${points.join(" ")} ${width},${height}`} fill="url(#chart-fill)" stroke="none" />
        <polyline points={points.join(" ")} fill="none" stroke="var(--accent)" strokeWidth="3" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="chart-axis">
        <span>{data.points[0].date}</span>
        <span>{last.date}</span>
      </div>
    </>
  );
}

function App() {
  const [activePage, setActivePage] = useState<"portfolio" | "settings">("portfolio");
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState<PositionForm>(emptyForm);
  const [editingLot, setEditingLot] = useState<{ lot: Lot; ticker: string; currency: string } | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [darkMode, setDarkMode] = useState(() => localStorage.getItem("portfolio-theme") === "dark");
  const [stockMatches, setStockMatches] = useState<StockMatch[]>([]);
  const [searchingStocks, setSearchingStocks] = useState(false);
  const [searchError, setSearchError] = useState("");
  const [activeOption, setActiveOption] = useState(-1);
  const [selectedSearchTicker, setSelectedSearchTicker] = useState("");
  const [collectionStockId, setCollectionStockId] = useState("");
  const [collectionTask, setCollectionTask] = useState<CollectionTask | null>(null);
  const [collectionFeedback, setCollectionFeedback] = useState<{ kind: "success" | "error"; message: string } | null>(null);

  async function loadPortfolio() {
    setError("");
    try {
      const [portfolioData, performanceData] = await Promise.all([
        request<Portfolio>("/api/portfolio"),
        request<Performance>("/api/portfolio/performance"),
      ]);
      setPortfolio(portfolioData);
      setPerformance(performanceData);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "Unable to load portfolio.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadPortfolio();
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = darkMode ? "dark" : "light";
    localStorage.setItem("portfolio-theme", darkMode ? "dark" : "light");
  }, [darkMode]);

  useEffect(() => {
    const query = form.ticker.trim();
    if (editingLot || query.length < 1 || query === selectedSearchTicker) {
      setStockMatches([]);
      setSearchingStocks(false);
      setSearchError("");
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(async () => {
      setSearchingStocks(true);
      setSearchError("");
      try {
        const matches = await request<StockMatch[]>(`/api/stocks/search?query=${encodeURIComponent(query)}`);
        if (!cancelled) setStockMatches(matches);
      } catch (searchFailure) {
        if (!cancelled) {
          setStockMatches([]);
          setSearchError(searchFailure instanceof Error ? searchFailure.message : "Stock search is unavailable.");
        }
      } finally {
        if (!cancelled) setSearchingStocks(false);
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [form.ticker, editingLot, selectedSearchTicker]);

  useEffect(() => {
    if (!collectionTask?.task_id || terminalCollectionStatuses.includes(collectionTask.status.toLowerCase())) return;
    let cancelled = false;
    const timer = window.setTimeout(async () => {
      try {
        const task = await request<CollectionTask>(`/api/collection/run/${encodeURIComponent(collectionTask.task_id)}`);
        if (cancelled) return;
        const status = task.status.toLowerCase();
        if (terminalCollectionStatuses.includes(status)) {
          setCollectionTask(task);
          if (successfulCollectionStatuses.includes(status)) {
            setCollectionFeedback({ kind: "success", message: collectionSuccessMessage(task) });
            await loadPortfolio();
          } else {
            setCollectionFeedback({ kind: "error", message: task.error || "Collection failed. Please try again." });
          }
        } else {
          setCollectionTask(task);
        }
      } catch (pollError) {
        if (!cancelled) {
          setCollectionTask(null);
          setCollectionFeedback({ kind: "error", message: pollError instanceof Error ? pollError.message : "Unable to check collection status." });
        }
      }
    }, 1800);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [collectionTask]);

  const positions = portfolio?.positions ?? [];
  const allocation = useMemo(() => {
    return positions.map((position) => ({
      ticker: position.ticker,
      percent: position.weight_percent,
      currency: position.currency,
    }));
  }, [positions]);
  const total = portfolio?.totals;

  async function submitPosition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      if (editingLot) {
        await request(`/api/positions/${editingLot.lot.id}`, {
          method: "PATCH",
          body: JSON.stringify({
            buying_date: form.buying_date,
            buying_price_per_share: Number(form.buying_price_per_share),
            exchange: form.exchange,
            ...(form.quantity ? { quantity: Number(form.quantity) } : { invested_amount: Number(form.invested_amount) }),
          }),
        });
      } else {
        await request("/api/positions", {
          method: "POST",
          body: JSON.stringify({
            ticker: form.ticker,
            buying_date: form.buying_date,
            buying_price_per_share: Number(form.buying_price_per_share),
            ...(form.exchange ? { exchange: form.exchange } : {}),
            ...(form.quantity ? { quantity: Number(form.quantity) } : { invested_amount: Number(form.invested_amount) }),
            currency: form.currency,
          }),
        });
      }
      setShowForm(false);
      setEditingLot(null);
      setForm(emptyForm());
      await loadPortfolio();
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "Unable to save position.");
    } finally {
      setSaving(false);
    }
  }

  function editLot(position: Position, lot: Lot) {
    setEditingLot({ lot, ticker: position.ticker, currency: position.currency });
    setForm({
      ticker: position.ticker,
      buying_date: lot.purchase_date,
      buying_price_per_share: String(lot.purchase_price),
      exchange: "",
      quantity: String(lot.quantity),
      invested_amount: "",
      currency: position.currency,
    });
    setShowForm(true);
  }

  async function deleteLot(lot: Lot) {
    if (!window.confirm("Delete this purchase lot?")) return;
    try {
      await request(`/api/positions/${lot.id}`, { method: "DELETE" });
      await loadPortfolio();
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : "Unable to delete position.");
    }
  }

  function openCreateForm() {
    setEditingLot(null);
    setSelectedSearchTicker("");
    setForm(emptyForm());
    setShowForm(true);
  }

  function chooseStock(match: StockMatch) {
    setSelectedSearchTicker(match.symbol);
    setForm((current) => ({
      ...current,
      ticker: match.symbol,
      exchange: match.exchange || current.exchange,
      currency: match.currency || current.currency,
    }));
    setStockMatches([]);
    setActiveOption(-1);
  }

  async function launchCollection() {
    setCollectionFeedback(null);
    setCollectionTask(null);
    try {
      const task = await request<CollectionTask>("/api/collection/run", {
        method: "POST",
        body: JSON.stringify(collectionStockId ? { stock_id: Number(collectionStockId) } : {}),
      });
      if (!task.task_id) throw new Error("Collection started, but the server did not return a task ID.");
      const status = task.status?.toLowerCase() || "queued";
      if (successfulCollectionStatuses.includes(status)) {
        setCollectionTask(task);
        setCollectionFeedback({ kind: "success", message: collectionSuccessMessage(task) });
        await loadPortfolio();
      } else if (failedCollectionStatuses.includes(status)) {
        setCollectionTask(task);
        setCollectionFeedback({ kind: "error", message: task.error || "Collection failed. Please try again." });
      } else {
        setCollectionTask({ ...task, status });
      }
    } catch (launchError) {
      setCollectionFeedback({ kind: "error", message: launchError instanceof Error ? launchError.message : "Unable to start collection." });
    }
  }

  const collectionRunning = Boolean(collectionTask?.task_id && !terminalCollectionStatuses.includes(collectionTask.status.toLowerCase()));

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Mon Pti’Pécule" onClick={(event) => { event.preventDefault(); setActivePage("portfolio"); }}>
          <img className="brand-mark" src="/favicon.svg" alt="" />
          <span>Mon Pti’Pécule<span className="brand-light"> / portfolio</span></span>
        </a>
        <div className="top-actions">
          <span className="market-status"><i /> Portfolio workspace</span>
          <button className={`button ${activePage === "settings" ? "button-primary" : "button-quiet"}`} onClick={() => setActivePage(activePage === "settings" ? "portfolio" : "settings")}>
            {activePage === "settings" ? "Portfolio" : "Settings"}
          </button>
          <button className="icon-button" onClick={() => setDarkMode((mode) => !mode)} aria-label="Toggle color theme">
            {darkMode ? "☼" : "◐"}
          </button>
          {activePage === "portfolio" && <button className="button button-primary" onClick={openCreateForm}>＋ Add position</button>}
        </div>
      </header>

      {activePage === "settings" ? <SettingsPage /> : <>
      <section className="page-heading">
        <div>
          <p className="eyebrow">OVERVIEW <span>·</span> {new Date().toLocaleDateString(undefined, { month: "long", day: "numeric", year: "numeric" })}</p>
          <h1>Your portfolio</h1>
          <p className="subtitle">A clear view of what you own and how it’s moving.</p>
        </div>
        <button className="button button-quiet" onClick={() => void loadPortfolio()} aria-label="Refresh portfolio">↻ <span>Refresh</span></button>
      </section>

      {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}

      <section className="collection-bar panel" aria-labelledby="collection-title">
        <div className="collection-copy">
          <span className="collection-mark" aria-hidden="true">↻</span>
          <div><h2 id="collection-title">Market data collection</h2><p>All stocks means active holdings. A selected-stock run also syncs date-wide news.</p></div>
        </div>
        <div className="collection-controls">
          <label className="sr-only" htmlFor="collection-stock">Stock to collect</label>
          <select id="collection-stock" aria-describedby="collection-scope-help" value={collectionStockId} onChange={(event) => setCollectionStockId(event.target.value)} disabled={collectionRunning}>
            <option value="">All stocks</option>
            {positions.map((position) => <option value={position.stock_id} key={position.stock_id}>{position.ticker} · {position.name}</option>)}
          </select>
          <button className="button button-primary" onClick={() => void launchCollection()} disabled={collectionRunning} aria-busy={collectionRunning}>
            {collectionRunning ? <><span className="spinner" aria-hidden="true" /> Collecting…</> : "Run collection"}
          </button>
        </div>
        <span className="sr-only" id="collection-scope-help">Choose all active holdings or one active holding. News synchronization remains date-wide for either option.</span>
        {(collectionRunning || collectionFeedback) && (
          <div className={`collection-feedback ${collectionFeedback?.kind ?? "working"}`} role={collectionFeedback?.kind === "error" ? "alert" : "status"} aria-live="polite">
            {collectionFeedback?.message ?? `${collectionTask?.status === "queued" ? "Queued" : "Collection in progress"}${collectionTask?.message ? ` — ${collectionTask.message}` : "…"}`}
          </div>
        )}
      </section>

      {portfolio?.requires_fx_conversion && (
        <div className="notice" role="status">
          Mixed-currency holdings are shown separately. EUR conversion is not yet available, so wallet-wide totals and weights are withheld.
        </div>
      )}

      <section className="stat-grid" aria-label="Portfolio summary">
        <article className="stat-card stat-primary">
          <div className="stat-top"><span>Portfolio value</span><span className="stat-icon">◈</span></div>
          <strong>{loading ? "…" : money(total?.current_value ?? null, portfolio?.base_currency ?? "EUR")}</strong>
          <small>{portfolio?.base_currency ?? "EUR"} base currency</small>
        </article>
        <article className="stat-card">
          <div className="stat-top"><span>Total invested</span><span className="stat-icon">↗</span></div>
          <strong>{loading ? "…" : money(total?.invested_amount ?? null, portfolio?.base_currency ?? "EUR")}</strong>
          <small>{positions.reduce((sum, position) => sum + position.lots.length, 0)} purchase lots</small>
        </article>
        <article className="stat-card">
          <div className="stat-top"><span>Daily change</span><span className={`stat-icon ${total?.daily_change != null && total.daily_change < 0 ? "negative" : ""}`}>↕</span></div>
          <strong className={total?.daily_change != null && total.daily_change < 0 ? "negative" : "positive"}>
            {loading ? "…" : money(total?.daily_change ?? null, portfolio?.base_currency ?? "EUR")}
          </strong>
          <small>{total?.daily_change_percent == null ? "Needs two stored market closes" : `${total.daily_change_percent >= 0 ? "+" : ""}${total.daily_change_percent.toFixed(2)}% since prior close`}</small>
        </article>
        <article className="stat-card">
          <div className="stat-top"><span>Total gain / loss</span><span className={`stat-icon ${total?.gain_loss != null && total.gain_loss < 0 ? "negative" : ""}`}>⌁</span></div>
          <strong className={total?.gain_loss != null && total.gain_loss < 0 ? "negative" : "positive"}>
            {loading ? "…" : money(total?.gain_loss ?? null, portfolio?.base_currency ?? "EUR")}
          </strong>
          <small>{total?.gain_loss_percent == null ? "Awaiting complete price history" : `${total.gain_loss_percent >= 0 ? "+" : ""}${total.gain_loss_percent.toFixed(2)}% overall`}</small>
        </article>
      </section>

      <section className="content-grid">
        <article className="panel performance-panel">
          <div className="panel-heading">
            <div><p className="eyebrow">PERFORMANCE</p><h2>Portfolio over time</h2></div>
            <span className="panel-period">Since first purchase</span>
          </div>
          {performance ? <PerformanceChart data={performance} /> : <div className="chart-empty">Loading performance…</div>}
        </article>
        <article className="panel allocation-panel">
          <div className="panel-heading">
            <div><p className="eyebrow">ALLOCATION</p><h2>By position</h2></div>
            <span className="panel-period">{positions.length} assets</span>
          </div>
          {positions.length === 0 ? (
            <div className="chart-empty">Add your first position to see allocation.</div>
          ) : (
            <div className="allocation-list">
              {allocation.map((item, index) => (
                <div className="allocation-item" key={item.ticker}>
                  <div className="allocation-label"><span className={`ticker-dot dot-${index % 5}`}>{item.ticker.slice(0, 1)}</span><strong>{item.ticker}</strong><span>{item.percent === null ? item.currency : `${item.percent.toFixed(1)}%`}</span></div>
                  <div className="allocation-track"><div className={`allocation-fill fill-${index % 5}`} style={{ width: `${item.percent ?? 0}%` }} /></div>
                </div>
              ))}
            </div>
          )}
        </article>
      </section>

      <section className="panel holdings-panel">
        <div className="panel-heading holdings-heading">
          <div><p className="eyebrow">YOUR HOLDINGS</p><h2>Positions</h2></div>
          <span className="panel-period">{positions.length} assets · prices from latest stored close</span>
        </div>
        {loading ? <div className="table-state">Loading your positions…</div> : positions.length === 0 ? (
          <div className="empty-state"><div className="empty-icon">↗</div><h3>Your portfolio starts here</h3><p>Add a stock purchase to see your holdings, performance, and allocation.</p><button className="button button-primary" onClick={openCreateForm}>Add your first position</button></div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead><tr><th>Company</th><th>Shares</th><th>Avg. cost</th><th>Last close</th><th>Market value</th><th>Gain / loss</th><th>Weight</th><th><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {positions.map((position) => (
                  <tr key={position.stock_id}>
                    <td><div className="company-cell"><span className="company-avatar">{position.ticker.slice(0, 1)}</span><span><strong>{position.ticker}</strong><small>{position.name}</small></span></div></td>
                    <td>{compactNumber(position.quantity)}</td>
                    <td>{money(position.average_cost_per_share, position.currency)}</td>
                    <td><span>{money(position.current_price, position.currency)}</span><small className="cell-sub">{position.current_price_date ?? "No price yet"}</small></td>
                    <td>{money(position.current_value, position.currency)}</td>
                    <td>
                      <span className={position.gain_loss !== null && position.gain_loss < 0 ? "negative" : "positive"}>{money(position.gain_loss, position.currency)}</span>
                      <small className={`cell-sub ${position.gain_loss_percent !== null && position.gain_loss_percent < 0 ? "negative" : "positive"}`}>{position.gain_loss_percent === null ? "—" : `${position.gain_loss_percent >= 0 ? "+" : ""}${position.gain_loss_percent.toFixed(2)}%`}</small>
                    </td>
                    <td>{position.weight_percent === null ? "—" : `${position.weight_percent.toFixed(1)}%`}</td>
                    <td>
                      <details className="lot-menu"><summary aria-label={`Manage ${position.ticker} purchase lots`}>•••</summary>
                        <div className="lot-popover">{position.lots.map((lot) => <div key={lot.id} className="lot-row"><span>{lot.purchase_date} · {compactNumber(lot.quantity)} shares</span><button onClick={() => editLot(position, lot)}>Edit</button><button className="danger-action" onClick={() => void deleteLot(lot)}>Delete</button></div>)}</div>
                      </details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <footer className="disclaimer">
        <span className="disclaimer-mark">i</span>
        <p><strong>Important:</strong> AI-generated analysis is an estimate, not financial advice. Market data may be delayed or incomplete. Always do your own research.</p>
      </footer>

      {showForm && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setShowForm(false); }}>
          <section className="position-modal" role="dialog" aria-modal="true" aria-labelledby="position-form-title" onKeyDown={(event) => { if (event.key === "Escape") setShowForm(false); }}>
            <div className="modal-heading"><div><p className="eyebrow">{editingLot ? "UPDATE LOT" : "NEW PURCHASE"}</p><h2 id="position-form-title">{editingLot ? `Edit ${editingLot.ticker}` : "Add a position"}</h2></div><button className="icon-button" onClick={() => setShowForm(false)} aria-label="Close dialog">×</button></div>
            <form onSubmit={(event) => void submitPosition(event)}>
              {!editingLot && <div className="autocomplete-wrap"><label htmlFor="ticker-search">Ticker / symbol</label><input id="ticker-search" autoFocus required maxLength={32} placeholder="Search a company or symbol" value={form.ticker} autoComplete="off" role="combobox" aria-autocomplete="list" aria-expanded={stockMatches.length > 0} aria-controls="stock-search-results" aria-activedescendant={activeOption >= 0 ? `stock-option-${activeOption}` : undefined} onKeyDown={(event) => {
                if (event.key === "ArrowDown" && stockMatches.length) { event.preventDefault(); setActiveOption((activeOption + 1) % stockMatches.length); }
                if (event.key === "ArrowUp" && stockMatches.length) { event.preventDefault(); setActiveOption((activeOption - 1 + stockMatches.length) % stockMatches.length); }
                if (event.key === "Enter" && activeOption >= 0 && stockMatches[activeOption]) { event.preventDefault(); chooseStock(stockMatches[activeOption]); }
                if (event.key === "Escape") { setStockMatches([]); setActiveOption(-1); }
              }} onChange={(event) => { setSelectedSearchTicker(""); setForm({ ...form, ticker: event.target.value.toUpperCase() }); setActiveOption(-1); }} />
                {searchingStocks && <small className="search-hint" role="status">Searching stocks…</small>}
                {searchError && <small className="search-hint search-error" role="status">{searchError}</small>}
                {!searchingStocks && !searchError && form.ticker.trim() && stockMatches.length === 0 && <small className="search-hint">No matches found. You can still enter a symbol manually.</small>}
                {stockMatches.length > 0 && <ul className="autocomplete-list" id="stock-search-results" role="listbox" aria-label="Stock search results">{stockMatches.map((match, index) => <li key={`${match.symbol}-${match.exchange}`} role="presentation"><button type="button" id={`stock-option-${index}`} role="option" aria-selected={activeOption === index} className={activeOption === index ? "active" : ""} onMouseDown={(event) => event.preventDefault()} onClick={() => chooseStock(match)}><strong>{match.symbol}</strong><span>{match.name}</span><small>{[match.exchange, match.region, match.currency].filter(Boolean).join(" · ")}</small></button></li>)}</ul>}
              </div>}
              {!editingLot && <label>Exchange <span className="optional-label">optional</span><input maxLength={32} placeholder="e.g. NASDAQ" value={form.exchange} onChange={(event) => setForm({ ...form, exchange: event.target.value.toUpperCase() })} /></label>}
              <div className="form-row">
                <label>Buying date<input autoFocus={Boolean(editingLot)} required type="date" value={form.buying_date} onChange={(event) => setForm({ ...form, buying_date: event.target.value })} /></label>
                <label>Price per share<input required type="number" step="any" min="0.000001" value={form.buying_price_per_share} onChange={(event) => setForm({ ...form, buying_price_per_share: event.target.value })} /></label>
              </div>
              <div className="form-row">
                <label>Shares<input type="number" step="any" min="0.0000000001" value={form.quantity} onChange={(event) => setForm({ ...form, quantity: event.target.value, invested_amount: "" })} placeholder="e.g. 2.5" /></label>
                <label>Or invested amount<input type="number" step="any" min="0.01" value={form.invested_amount} onChange={(event) => setForm({ ...form, invested_amount: event.target.value, quantity: "" })} placeholder="e.g. 500" /></label>
              </div>
              {!editingLot && <label>Purchase currency<input required minLength={3} maxLength={3} value={form.currency} onChange={(event) => setForm({ ...form, currency: event.target.value.toUpperCase() })} /><small>Use the currency of the buying price; EUR conversion is not yet available.</small></label>}
              <div className="modal-actions"><button type="button" className="button button-quiet" onClick={() => setShowForm(false)}>Cancel</button><button className="button button-primary" disabled={saving || (!form.quantity && !form.invested_amount)}>{saving ? "Saving…" : editingLot ? "Save changes" : "Add position"}</button></div>
            </form>
          </section>
        </div>
      )}
      </>}
    </main>
  );
}

export default App;
