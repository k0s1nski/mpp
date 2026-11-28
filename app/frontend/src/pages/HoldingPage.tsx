import { useEffect, useMemo, useState } from "react";
import type { PortfolioState } from "../App";
import { errorMessage, request, type NewsReports, type StockValue } from "../api";
import ArticleList from "../components/ArticleList";
import LineChart from "../components/LineChart";
import { ageLabel, daysBetween, longDay, money, percent, quantity, shiftDay, shortDay, signedMoney, today, trendClass } from "../format";
import { positionFreshness } from "../freshness";
import { routeHref } from "../router";

const ranges = [
  { key: "1M", label: "1 month", days: 31 },
  { key: "3M", label: "3 months", days: 92 },
  { key: "1Y", label: "1 year", days: 366 },
  { key: "ALL", label: "All", days: Infinity },
] as const;
type RangeKey = (typeof ranges)[number]["key"];

type LegacyNews = { id: number; title: string | null; resume: string; date: string };

export default function HoldingPage({ portfolio, loading, fetchingPrices, openDialog, deleteLot, stockId }: PortfolioState & { stockId: number }) {
  const position = portfolio?.positions.find((candidate) => candidate.stock_id === stockId) ?? null;
  const [values, setValues] = useState<StockValue[] | null>(null);
  const [valuesError, setValuesError] = useState("");
  const [range, setRange] = useState<RangeKey>("3M");
  const [legacyNews, setLegacyNews] = useState<LegacyNews[]>([]);
  // Reload the chart when new prices arrive (e.g. right after a purchase is saved).
  const lastCloseDate = position?.current_price_date ?? null;

  useEffect(() => {
    let cancelled = false;
    setValues(null);
    setValuesError("");
    request<StockValue[]>(`/api/stocks/${stockId}/values`)
      .then((rows) => { if (!cancelled) setValues(dedupeByDate(rows)); })
      .catch((failure) => { if (!cancelled) setValuesError(errorMessage(failure, "Price history could not be loaded.")); });
    request<LegacyNews[]>(`/api/stocks/${stockId}/news`)
      .then((rows) => { if (!cancelled) setLegacyNews([...rows].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5)); })
      .catch(() => { if (!cancelled) setLegacyNews([]); });
    return () => { cancelled = true; };
  }, [stockId, lastCloseDate]);

  const chartPoints = useMemo(() => {
    if (!values?.length) return [];
    const selected = ranges.find((candidate) => candidate.key === range)!;
    const lastDay = values[values.length - 1].date;
    const inRange = values.filter((row) => daysBetween(row.date, lastDay) <= selected.days);
    return inRange.map((row) => ({ date: row.date, value: row.close }));
  }, [values, range]);

  if (loading && !portfolio) return <div className="table-state">Loading holding…</div>;
  if (!position) {
    return (
      <section className="empty-state panel">
        <h1>Holding not found</h1>
        <p>This holding is not in your portfolio, or its last purchase was deleted.</p>
        <a className="button button-quiet" href={routeHref({ page: "portfolio" })}>Back to portfolio</a>
      </section>
    );
  }

  const freshness = positionFreshness(position);
  const firstVisible = chartPoints[0]?.date;
  const markers = position.lots
    .filter((lot) => !firstVisible || lot.purchase_date >= firstVisible)
    .map((lot) => ({ date: lot.purchase_date, label: `Bought ${quantity(lot.quantity)} at ${money(lot.purchase_price, position.currency)}` }));
  const rangeChange = chartPoints.length > 1 ? chartPoints[chartPoints.length - 1].value - chartPoints[0].value : null;
  const rangeChangePercent = rangeChange !== null && chartPoints[0].value ? (rangeChange / chartPoints[0].value) * 100 : null;

  return (
    <>
      <nav className="breadcrumb" aria-label="Breadcrumb"><a href={routeHref({ page: "portfolio" })}>Portfolio</a><span aria-hidden="true">/</span><span aria-current="page">{position.ticker}</span></nav>

      <section className="holding-hero">
        <div className="holding-identity">
          <span className="company-avatar large" aria-hidden="true">{position.ticker.slice(0, 1)}</span>
          <div>
            <h1>{position.ticker}</h1>
            <p className="subtitle">{position.name}, priced in {position.currency}</p>
          </div>
        </div>
        <div className="holding-price">
          <strong>{money(position.current_price, position.currency)}</strong>
          <span className={trendClass(position.daily_change)}>{signedMoney(position.daily_change, position.currency)} ({percent(position.daily_change_percent)}) today</span>
          <small className={`freshness-text ${freshness.state}`}>
            {freshness.state === "missing" ? (fetchingPrices.includes(position.ticker) ? "Fetching prices…" : "No price collected yet") : `Last close ${shortDay(position.current_price_date!)}, ${ageLabel(freshness.ageDays!)}`}
          </small>
        </div>
      </section>

      <section className="panel price-panel" aria-labelledby="price-title">
        <div className="panel-heading">
          <div>
            <h2 id="price-title">Price history</h2>
            {rangeChange !== null && <p className="panel-note"><span className={trendClass(rangeChange)}>{signedMoney(rangeChange, position.currency)} ({percent(rangeChangePercent)})</span> over this period</p>}
          </div>
          <div className="segmented" role="group" aria-label="Chart period">
            {ranges.map((option) => (
              <button key={option.key} className={range === option.key ? "active" : ""} aria-pressed={range === option.key} onClick={() => setRange(option.key)} title={option.label}>{option.key}</button>
            ))}
          </div>
        </div>
        {valuesError ? <div className="chart-empty" role="alert">{valuesError}</div>
          : values === null ? <div className="chart-empty">Loading price history…</div>
          : chartPoints.length < 2 ? <div className="chart-empty">Not enough collected prices for a chart yet. Run a collection for {position.ticker} from the Data page.</div>
          : (
            <>
              <LineChart
                label={`${position.ticker} closing price`}
                points={chartPoints}
                reference={{ value: position.average_cost_per_share, label: "Your average cost" }}
                markers={markers}
                formatValue={(value) => money(value, position.currency)}
                height={300}
              />
              <p className="chart-legend"><i className="legend-line" /> Closing price <i className="legend-reference" /> Your average cost <i className="legend-marker" /> Your purchases</p>
            </>
          )}
      </section>

      <section className="stat-grid" aria-label={`${position.ticker} summary`}>
        <article className="stat-card"><span className="stat-label">Shares</span><strong>{quantity(position.quantity)}</strong><small>{position.lots.length} {position.lots.length === 1 ? "purchase" : "purchases"}</small></article>
        <article className="stat-card"><span className="stat-label">Average cost</span><strong>{money(position.average_cost_per_share, position.currency)}</strong><small>{money(position.invested_amount, position.currency)} invested</small></article>
        <article className="stat-card"><span className="stat-label">Value</span><strong>{money(position.current_value, position.currency)}</strong><small>{position.weight_percent === null ? "Weight needs EUR conversion" : `${position.weight_percent.toFixed(1)}% of the portfolio`}</small></article>
        <article className="stat-card"><span className="stat-label">Gain or loss</span><strong className={trendClass(position.gain_loss)}>{signedMoney(position.gain_loss, position.currency)}</strong><small className={trendClass(position.gain_loss_percent)}>{percent(position.gain_loss_percent)} overall</small></article>
      </section>

      <section className="holding-columns">
        <section className="panel" aria-labelledby="lots-title">
          <div className="panel-heading">
            <h2 id="lots-title">Purchases</h2>
            <button className="button button-quiet button-small" onClick={() => openDialog({ mode: "create", ticker: position.ticker })}>Add purchase</button>
          </div>
          <div className="table-scroll flat">
            <table className="lots-table">
              <thead><tr><th scope="col">Date</th><th scope="col">Shares</th><th scope="col">Price</th><th scope="col">Invested</th><th scope="col">Result</th><th scope="col"><span className="sr-only">Actions</span></th></tr></thead>
              <tbody>
                {[...position.lots].sort((a, b) => a.purchase_date.localeCompare(b.purchase_date)).map((lot) => {
                  const result = position.current_price === null ? null : (position.current_price - lot.purchase_price) * lot.quantity;
                  const resultPercent = position.current_price === null ? null : ((position.current_price - lot.purchase_price) / lot.purchase_price) * 100;
                  return (
                    <tr key={lot.id}>
                      <td data-label="Date">{shortDay(lot.purchase_date)}</td>
                      <td data-label="Shares">{quantity(lot.quantity)}</td>
                      <td data-label="Price">{money(lot.purchase_price, position.currency)}</td>
                      <td data-label="Invested">{money(lot.invested_amount, position.currency)}</td>
                      <td data-label="Result"><span className={trendClass(result)}>{signedMoney(result, position.currency)}</span><small className={`cell-sub ${trendClass(resultPercent)}`}>{percent(resultPercent)}</small></td>
                      <td className="row-actions">
                        <button className="text-button" onClick={() => openDialog({ mode: "edit", lot, ticker: position.ticker, currency: position.currency })} aria-label={`Edit purchase of ${shortDay(lot.purchase_date)}`}>Edit</button>
                        <button className="text-button danger" onClick={() => void deleteLot(lot)} aria-label={`Delete purchase of ${shortDay(lot.purchase_date)}`}>Delete</button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <HoldingNews stockId={stockId} ticker={position.ticker} initialDay={position.current_price_date ?? today()} legacyNews={legacyNews} />
      </section>
    </>
  );
}

function HoldingNews({ stockId, ticker, initialDay, legacyNews }: { stockId: number; ticker: string; initialDay: string; legacyNews: LegacyNews[] }) {
  const [day, setDay] = useState(initialDay);
  const [reports, setReports] = useState<NewsReports | null>(null);
  const [error, setError] = useState("");

  useEffect(() => setDay(initialDay), [initialDay]);

  useEffect(() => {
    let cancelled = false;
    setReports(null);
    setError("");
    request<NewsReports>(`/api/news/reports/${day}`)
      .then((data) => { if (!cancelled) setReports(data); })
      .catch((failure) => { if (!cancelled) setError(errorMessage(failure, "News could not be loaded.")); });
    return () => { cancelled = true; };
  }, [day]);

  const report = reports?.stock_reports.find((candidate) => candidate.scope_key === String(stockId));

  return (
    <section className="panel" aria-labelledby="holding-news-title">
      <div className="panel-heading">
        <div>
          <h2 id="holding-news-title">News</h2>
          <p className="panel-note">{longDay(day)}</p>
        </div>
        <div className="day-stepper" role="group" aria-label="News day">
          <button className="icon-button small" onClick={() => setDay(shiftDay(day, -1))} aria-label="Previous day">‹</button>
          <button className="icon-button small" onClick={() => setDay(shiftDay(day, 1))} disabled={day >= today()} aria-label="Next day">›</button>
        </div>
      </div>
      {error ? <div className="chart-empty" role="alert">{error}</div>
        : !reports ? <div className="chart-empty">Loading news…</div>
        : !report || report.articles.length === 0 ? <div className="chart-empty">No articles about {ticker} were collected for this day.</div>
        : <ArticleList articles={report.articles} />}
      {legacyNews.length > 0 && (
        <details className="legacy-news">
          <summary>Earlier stored summaries ({legacyNews.length})</summary>
          {legacyNews.map((item) => <div key={item.id} className="legacy-item"><strong>{item.title ?? shortDay(item.date)}</strong><p>{item.resume}</p></div>)}
        </details>
      )}
    </section>
  );
}

/** One close per day, oldest first (several providers can store the same date). */
function dedupeByDate(rows: StockValue[]): StockValue[] {
  const byDate = new Map<string, StockValue>();
  for (const row of rows) byDate.set(row.date, row);
  return [...byDate.values()].sort((a, b) => a.date.localeCompare(b.date));
}
