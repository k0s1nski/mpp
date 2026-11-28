import type { PortfolioState } from "../App";
import LineChart from "../components/LineChart";
import { ageLabel, daysBetween, longDay, money, percent, quantity, signedMoney, today, trendClass } from "../format";
import { portfolioFreshness } from "../freshness";
import { navigate, routeHref } from "../router";

export default function PortfolioPage({ portfolio, performance, loading, fetchingPrices, openDialog }: PortfolioState) {
  const positions = portfolio?.positions ?? [];
  const totals = portfolio?.totals;
  const base = portfolio?.base_currency ?? "EUR";
  const freshness = portfolioFreshness(positions);
  const lotCount = positions.reduce((sum, position) => sum + position.lots.length, 0);
  const show = (value: string) => (loading ? "…" : value);

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Your portfolio</h1>
          <p className="subtitle">{longDay(today())}</p>
        </div>
        {positions.length > 0 && <FreshnessLink {...freshness} />}
      </section>

      {portfolio?.requires_fx_conversion && (
        <div className="notice" role="status">
          You hold positions in more than one currency. Totals and weights need conversion to EUR, which is not available yet, so each currency is shown separately.
        </div>
      )}

      <section className="stat-grid" aria-label="Portfolio summary">
        <article className="stat-card stat-primary">
          <span className="stat-label">Portfolio value</span>
          <strong>{show(money(totals?.current_value, base))}</strong>
          <small>{positions.length} {positions.length === 1 ? "holding" : "holdings"}, in {base}</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Invested</span>
          <strong>{show(money(totals?.invested_amount, base))}</strong>
          <small>{lotCount} {lotCount === 1 ? "purchase" : "purchases"}</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Today</span>
          <strong className={trendClass(totals?.daily_change)}>{show(signedMoney(totals?.daily_change, base))}</strong>
          <small>{totals?.daily_change_percent == null ? "Needs two stored closes" : `${percent(totals.daily_change_percent)} since the previous close`}</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Total gain or loss</span>
          <strong className={trendClass(totals?.gain_loss)}>{show(signedMoney(totals?.gain_loss, base))}</strong>
          <small>{totals?.gain_loss_percent == null ? "Waiting for prices" : `${percent(totals.gain_loss_percent)} on what you invested`}</small>
        </article>
      </section>

      {portfolio && portfolio.requires_fx_conversion && Object.keys(portfolio.currency_totals).length > 0 && (
        <section className="panel currency-totals" aria-label="Totals by currency">
          {Object.entries(portfolio.currency_totals).map(([currency, values]) => (
            <div key={currency}>
              <span className="stat-label">{currency}</span>
              <strong>{money(values.current_value, currency)}</strong>
              <small className={trendClass(values.gain_loss)}>{signedMoney(values.gain_loss, currency)} on {money(values.invested_amount, currency)}</small>
            </div>
          ))}
        </section>
      )}

      <section className="content-grid">
        <section className="panel performance-panel" aria-labelledby="performance-title">
          <div className="panel-heading">
            <h2 id="performance-title">Value over time</h2>
            <span className="legend"><i className="legend-line" /> Value <i className="legend-dash" /> Invested</span>
          </div>
          {!performance ? <div className="chart-empty">Loading history…</div>
            : performance.requires_fx_conversion ? <div className="chart-empty">History needs conversion to EUR because you hold more than one currency.</div>
            : performance.points.length < 2 ? <div className="chart-empty">History appears after two days of collected prices. Run a collection from the Data page.</div>
            : (
              <LineChart
                label="Portfolio value over time"
                points={performance.points.map((point) => ({ date: point.date, value: point.value }))}
                comparison={performance.points.map((point) => ({ date: point.date, value: point.invested_amount }))}
                comparisonLabel="Invested"
                formatValue={(value) => money(value, performance.currency)}
              />
            )}
        </section>
        <section className="panel allocation-panel" aria-labelledby="allocation-title">
          <div className="panel-heading"><h2 id="allocation-title">Allocation</h2></div>
          {positions.length === 0 ? <div className="chart-empty">Add a purchase to see how your money is spread.</div> : (
            <ul className="allocation-list">
              {[...positions].sort((a, b) => (b.weight_percent ?? 0) - (a.weight_percent ?? 0)).map((position, index) => (
                <li className="allocation-item" key={position.stock_id}>
                  <a className="allocation-label" href={routeHref({ page: "holding", stockId: position.stock_id })}>
                    <span className={`ticker-dot dot-${index % 5}`} aria-hidden="true">{position.ticker.slice(0, 1)}</span>
                    <strong>{position.ticker}</strong>
                    <span>{position.weight_percent === null ? position.currency : `${position.weight_percent.toFixed(1)}%`}</span>
                  </a>
                  <div className="allocation-track" aria-hidden="true"><div className={`allocation-fill fill-${index % 5}`} style={{ width: `${position.weight_percent ?? 0}%` }} /></div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </section>

      <section className="panel holdings-panel" aria-labelledby="holdings-title">
        <div className="panel-heading holdings-heading">
          <h2 id="holdings-title">Holdings</h2>
          <span className="panel-note">Select a holding for its chart, purchases and news</span>
        </div>
        {loading ? <div className="table-state">Loading holdings…</div> : positions.length === 0 ? (
          <div className="empty-state">
            <h3>No holdings yet</h3>
            <p>Add your first purchase. Prices, performance and news follow after the next collection.</p>
            <button className="button button-primary" onClick={() => openDialog({ mode: "create" })}>Add your first purchase</button>
          </div>
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr><th scope="col">Holding</th><th scope="col">Shares</th><th scope="col">Average cost</th><th scope="col">Last close</th><th scope="col">Value</th><th scope="col">Today</th><th scope="col">Gain or loss</th><th scope="col">Weight</th></tr>
              </thead>
              <tbody>
                {positions.map((position) => (
                  <tr key={position.stock_id} className="clickable-row" onClick={() => navigate({ page: "holding", stockId: position.stock_id })}>
                    <th scope="row">
                      <a className="company-cell" href={routeHref({ page: "holding", stockId: position.stock_id })} onClick={(event) => event.stopPropagation()}>
                        <span className="company-avatar" aria-hidden="true">{position.ticker.slice(0, 1)}</span>
                        <span><strong>{position.ticker}</strong><small>{position.name}</small></span>
                      </a>
                    </th>
                    <td>{quantity(position.quantity)}</td>
                    <td>{money(position.average_cost_per_share, position.currency)}</td>
                    <td>{money(position.current_price, position.currency)}<small className="cell-sub">{position.current_price_date ? ageLabel(daysBetween(position.current_price_date, today())) : fetchingPrices.includes(position.ticker) ? <span className="fetching">Fetching price…</span> : "No price yet"}</small></td>
                    <td>{money(position.current_value, position.currency)}</td>
                    <td className={trendClass(position.daily_change)}>{percent(position.daily_change_percent)}</td>
                    <td>
                      <span className={trendClass(position.gain_loss)}>{signedMoney(position.gain_loss, position.currency)}</span>
                      <small className={`cell-sub ${trendClass(position.gain_loss_percent)}`}>{percent(position.gain_loss_percent)}</small>
                    </td>
                    <td>{position.weight_percent === null ? "—" : `${position.weight_percent.toFixed(1)}%`}</td>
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

function FreshnessLink({ latestPriceDate, stale, missing }: ReturnType<typeof portfolioFreshness>) {
  const problems = stale + missing;
  const text = !latestPriceDate
    ? "No prices collected yet"
    : problems
      ? `${problems} ${problems === 1 ? "holding needs" : "holdings need"} fresh prices`
      : `Prices from ${ageLabel(daysBetween(latestPriceDate, today()))}`;
  return (
    <a className={`freshness-link ${problems || !latestPriceDate ? "warn" : ""}`} href={routeHref({ page: "data" })}>
      <i aria-hidden="true" /> {text}
    </a>
  );
}
