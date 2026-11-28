import { useEffect, useState, type ReactNode } from "react";
import type { PortfolioState } from "../App";
import { request, type BackgroundTask, type NewsReports } from "../api";
import { useBackgroundTask, type TaskOutcome } from "../hooks/useBackgroundTask";
import { ageLabel, daysBetween, longDay, money, shortDay, today } from "../format";
import { portfolioFreshness, positionFreshness, STALE_AFTER_DAYS, type Freshness } from "../freshness";
import { routeHref } from "../router";

function collectionSummary(task: BackgroundTask): string {
  const result = task.result;
  const parts: string[] = [];
  const processed = result?.prices?.stocks_processed;
  const rows = result?.prices?.rows_saved;
  const generated = result?.summaries?.generated;
  if (Number.isFinite(processed)) parts.push(`${processed} ${processed === 1 ? "holding" : "holdings"} processed`);
  if (Number.isFinite(rows)) parts.push(`${rows} ${rows === 1 ? "price" : "prices"} saved`);
  if (Number.isFinite(generated)) parts.push(`${generated} ${generated === 1 ? "summary" : "summaries"} written`);
  if (result?.news_sync === true) parts.push("news synced");
  if (result?.news_sync === false) parts.push("news sync incomplete");
  return parts.length ? `Collection finished: ${parts.join(", ")}.` : "Collection finished.";
}

const freshnessLabel: Record<Freshness, string> = { fresh: "Current", stale: "Stale", missing: "No price" };

export default function DataPage({ portfolio, loading, reload }: PortfolioState) {
  const positions = portfolio?.positions ?? [];
  const summary = portfolioFreshness(positions);
  const [scope, setScope] = useState("");
  const [newsToday, setNewsToday] = useState<number | null>(null);

  const collection = useBackgroundTask({
    startPath: "/api/collection/run",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: collectionSummary,
    onFinished: reload,
  });
  const stockUpdate = useBackgroundTask({
    startPath: "/api/run-agent",
    pollPath: (id) => `/api/run-agent/${encodeURIComponent(id)}`,
    describeSuccess: () => "Stock update finished: news synced and current prices requested.",
    onFinished: reload,
  });

  useEffect(() => {
    let cancelled = false;
    request<NewsReports>(`/api/news/reports/${today()}`)
      .then((data) => {
        if (!cancelled) setNewsToday([...data.stock_reports, ...data.industry_reports].reduce((sum, report) => sum + report.articles.length, 0));
      })
      .catch(() => { if (!cancelled) setNewsToday(null); });
    return () => { cancelled = true; };
  }, [collection.outcome, stockUpdate.outcome]);

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Data</h1>
          <p className="subtitle">Keep prices and news current, and see what each holding is missing.</p>
        </div>
      </section>

      <section className="health-summary" aria-label="Data summary">
        <HealthFigure label="Latest close" value={summary.latestPriceDate ? shortDay(summary.latestPriceDate) : "None"} note={summary.latestPriceDate ? ageLabel(daysBetween(summary.latestPriceDate, today())) : "Run a collection"} />
        <HealthFigure label="Current prices" value={loading ? "…" : `${summary.fresh} of ${positions.length}`} note={`Closes up to ${STALE_AFTER_DAYS} days old`} tone={positions.length && summary.fresh === positions.length ? "positive" : undefined} />
        <HealthFigure label="Needs attention" value={loading ? "…" : String(summary.stale + summary.missing)} note={`${summary.stale} stale, ${summary.missing} without a price`} tone={summary.stale + summary.missing ? "warn" : undefined} />
        <HealthFigure label="Articles today" value={newsToday === null ? "—" : String(newsToday)} note={longDay(today())} />
      </section>

      <section className="job-grid">
        <JobPanel
          id="collection"
          title="Market data collection"
          description="Fetches price history for your active holdings, syncs the day’s news, then writes the daily summaries."
          running={collection.running}
          status={collection.task?.status}
          outcome={collection.outcome}
          startedAt={collection.startedAt}
          actionLabel="Run collection"
          onStart={() => void collection.start(scope ? { stock_id: Number(scope) } : {})}
        >
          <label className="job-scope">Holdings to collect
            <select value={scope} onChange={(event) => setScope(event.target.value)} disabled={collection.running}>
              <option value="">All active holdings</option>
              {positions.map((position) => <option key={position.stock_id} value={position.stock_id}>{position.ticker}, {position.name}</option>)}
            </select>
          </label>
        </JobPanel>
        <JobPanel
          id="stock-update"
          title="Stock update"
          description="Syncs the day’s news and requests the current price for every stored stock with a ticker. No summaries are written."
          running={stockUpdate.running}
          status={stockUpdate.task?.status}
          outcome={stockUpdate.outcome}
          startedAt={stockUpdate.startedAt}
          actionLabel="Run stock update"
          onStart={() => void stockUpdate.start()}
        />
      </section>

      <section className="panel holdings-panel" aria-labelledby="freshness-title">
        <div className="panel-heading holdings-heading">
          <h2 id="freshness-title">Price freshness by holding</h2>
          <span className="panel-note">A close older than {STALE_AFTER_DAYS} days counts as stale</span>
        </div>
        {loading ? <div className="table-state">Loading holdings…</div> : positions.length === 0 ? (
          <div className="table-state">No holdings yet. Add a purchase, then run a collection.</div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead><tr><th scope="col">Holding</th><th scope="col">Status</th><th scope="col">Last close</th><th scope="col">Age</th><th scope="col">Price</th><th scope="col">Purchases</th></tr></thead>
              <tbody>
                {[...positions]
                  .map((position) => ({ position, freshness: positionFreshness(position) }))
                  .sort((a, b) => (b.freshness.ageDays ?? Infinity) - (a.freshness.ageDays ?? Infinity))
                  .map(({ position, freshness }) => (
                    <tr key={position.stock_id}>
                      <th scope="row"><a className="company-cell" href={routeHref({ page: "holding", stockId: position.stock_id })}><span className="company-avatar" aria-hidden="true">{position.ticker.slice(0, 1)}</span><span><strong>{position.ticker}</strong><small>{position.name}</small></span></a></th>
                      <td><span className={`status-pill ${freshness.state}`}>{freshnessLabel[freshness.state]}</span></td>
                      <td>{position.current_price_date ? shortDay(position.current_price_date) : "—"}</td>
                      <td>{freshness.ageDays === null ? "—" : ageLabel(freshness.ageDays)}</td>
                      <td>{money(position.current_price, position.currency)}</td>
                      <td>{position.lots.length}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function HealthFigure({ label, value, note, tone }: { label: string; value: string; note: string; tone?: "positive" | "warn" }) {
  return (
    <div className={`health-figure ${tone ?? ""}`}>
      <span className="stat-label">{label}</span>
      <strong>{value}</strong>
      <small>{note}</small>
    </div>
  );
}

type JobPanelProps = {
  id: string;
  title: string;
  description: string;
  running: boolean;
  status: string | undefined;
  outcome: TaskOutcome;
  startedAt: number | null;
  actionLabel: string;
  onStart: () => void;
  children?: ReactNode;
};

function JobPanel({ id, title, description, running, status, outcome, startedAt, actionLabel, onStart, children }: JobPanelProps) {
  const state = running ? (status === "running" ? "Running" : "Queued") : outcome?.kind === "success" ? "Finished" : outcome?.kind === "error" ? "Failed" : "Idle";
  return (
    <section className="panel job-panel" aria-labelledby={`${id}-title`}>
      <div className="panel-heading">
        <h2 id={`${id}-title`}>{title}</h2>
        <span className={`status-pill ${state.toLowerCase()}`}>{state}</span>
      </div>
      <p className="job-description">{description}</p>
      {children}
      <div className="job-actions">
        <button className="button button-primary" onClick={onStart} disabled={running} aria-busy={running}>
          {running ? <><span className="spinner" aria-hidden="true" /> Working…</> : actionLabel}
        </button>
        {startedAt && <small>Started at {new Date(startedAt).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</small>}
      </div>
      {(running || outcome) && (
        <div className={`job-feedback ${outcome?.kind ?? "working"}`} role={outcome?.kind === "error" ? "alert" : "status"} aria-live="polite">
          {outcome?.message ?? (status === "running" ? "Running. This can take a few minutes because of provider rate limits." : "Queued. It starts as soon as the worker is free.")}
        </div>
      )}
    </section>
  );
}
