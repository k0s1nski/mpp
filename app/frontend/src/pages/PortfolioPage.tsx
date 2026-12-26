import { useEffect, useState } from "react";
import type { AppState } from "../App";
import { describeRegeneration, request, type AccountSummary, type GeneratedText, type Position } from "../api";
import CardTable from "../components/CardTable";
import LineChart from "../components/LineChart";
import { StatusPill } from "../components/SignalCard";
import { frenchDates, money, num, quantity, ratio, shortDay, signedMoney, trendClass, weight } from "../format";
import { useBackgroundTask } from "../hooks/useBackgroundTask";
import { routeHref } from "../router";
import { useCanEdit } from "../auth/currentUser";

/** Default concentration threshold of the signals (spec §5.4). */
const CONCENTRATION_PCT = 15;

export default function PortfolioPage({ portfolio, performance, accounts, signals, loading, version, reload, openDialog }: AppState) {
  const canEdit = useCanEdit();
  const [digest, setDigest] = useState<GeneratedText | null>(null);
  const regenerate = useBackgroundTask({
    startPath: "/api/collection/explanations",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: (task) => describeRegeneration(task, "portfolio"),
    onFinished: reload,
  });
  useEffect(() => { request<GeneratedText | null>("/api/portfolio/digest").then(setDigest).catch(() => setDigest(null)); }, [version]);
  const positions = portfolio?.positions ?? [];
  const totals = portfolio?.totals;
  const show = (value: string) => (loading ? "…" : value);
  const accountName = (id: number) => accounts.find((item) => item.id === id)?.name ?? "";

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Placements</h1>
          <p className="subtitle">Actions, fonds et épargne salariale : positions, performance et signaux.</p>
        </div>
        {canEdit && positions.length > 0 && (
          <div className="heading-action">
            <button className="button button-quiet" disabled={regenerate.running} onClick={() => void regenerate.start({ instrument_id: null })}>
              {regenerate.running ? "Rédaction en cours…" : "Régénérer les analyses IA"}
            </button>
            <small>Réécrit les explications et le résumé de la semaine avec le modèle de Réglages.</small>
          </div>
        )}
      </section>

      {regenerate.running && (
        <p className="job-feedback working page-feedback" role="status">Le modèle rédige une explication par valeur puis le résumé de la semaine ; cela peut prendre une minute.</p>
      )}
      {!regenerate.running && regenerate.outcome && (
        <p className={`job-feedback ${regenerate.outcome.kind} page-feedback`} role="status">{regenerate.outcome.message}</p>
      )}

      <section className="stat-grid" aria-label="Résumé du portefeuille">
        <article className="stat-card stat-primary">
          <span className="stat-label">Valeur totale</span>
          <strong>{show(money(totals?.value))}</strong>
          <small>{totals?.incomplete ? <span className="status-pill warn" title="Certaines positions n'ont pas encore de cours">Incomplet</span> : `${positions.length} positions`}</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Investi</span>
          <strong>{show(money(totals?.invested))}</strong>
          <small>Prix de revient, frais compris</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Plus-value latente</span>
          <strong className={trendClass(totals?.unrealised)}>{show(signedMoney(totals?.unrealised))}</strong>
          <small>Avant impôts</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Réalisé &amp; dividendes</span>
          <strong className={trendClass(totals?.realised)}>{show(signedMoney(totals?.realised))}</strong>
          <small>Dividendes {money(totals?.dividends)}</small>
        </article>
      </section>

      <section className="panel holdings-panel" aria-labelledby="holdings-title">
        <div className="panel-heading holdings-heading">
          <h2 id="holdings-title">Positions</h2>
          <span className="panel-note">Ouvrez une valeur pour son graphique et ses règles</span>
        </div>
        {loading ? <div className="table-state">Chargement…</div> : positions.length === 0 ? (
          <div className="empty-state">
            <h3>Aucune position</h3>
            <p>Saisissez vos opérations : les cours et la performance suivent après la prochaine collecte.</p>
            {canEdit && <button className="button button-primary" onClick={() => openDialog({ mode: "create" })}>Saisir une première opération</button>}
          </div>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Positions (défilement)">
            <CardTable>
              <thead>
                <tr><th scope="col">Valeur</th><th scope="col">Compte</th><th scope="col">Quantité</th><th scope="col">PMP</th><th scope="col">Cours</th><th scope="col">Montant</th><th scope="col">Plus-value</th><th scope="col">Net si vendu</th></tr>
              </thead>
              <tbody>
                {positions.map((position) => <PositionRow key={`${position.account_id}-${position.instrument_id}`} position={position} accountName={accountName(position.account_id)} />)}
              </tbody>
            </CardTable>
          </div>
        )}
      </section>

      <div className="terminal-grid">
        <div className="terminal-main">
          <section className="panel performance-panel terminal-panel" aria-labelledby="performance-title">
            <div className="panel-heading">
              <h2 id="performance-title">Performance</h2>
              <span className="legend"><i className="legend-line" /> Valeur <i className="legend-dash" /> Investi</span>
            </div>
            <dl className="returns">
              <div><dt>Rendement annualisé (XIRR)</dt><dd className={trendClass(performance?.xirr)}>{ratio(performance?.xirr)}</dd></div>
              <div><dt>Rendement pondéré (TWR)</dt><dd className={trendClass(performance?.twr)}>{ratio(performance?.twr)}</dd></div>
              <div><dt>CAC 40 sur la période</dt><dd className={trendClass(performance?.benchmark.return)}>{ratio(performance?.benchmark.return)}</dd></div>
            </dl>
            {performance?.incomplete && <p className="muted-line"><span className="status-pill warn">Incomplet</span> Rendements calculés hors positions sans cours (valeur liquidative à saisir ou cours à collecter).</p>}
            {!performance ? <div className="chart-empty">Chargement…</div>
              : performance.series.length < 2 ? <div className="chart-empty">L'historique apparaît après deux jours de cours collectés.</div>
              : (
                <LineChart
                  label="Valeur du portefeuille dans le temps"
                  points={performance.series.map((point) => ({ date: point.date, value: point.value }))}
                  comparison={performance.series.map((point) => ({ date: point.date, value: point.invested }))}
                  comparisonLabel="Investi"
                  formatValue={(value) => money(value)}
                />
              )}
          </section>

          {digest && (
            <section className="panel ai-text terminal-panel" aria-labelledby="digest-title">
              <div className="panel-heading"><h2 id="digest-title">Résumé de la semaine</h2><span className="status-pill">Texte généré par IA</span></div>
              <p>{frenchDates(digest.text)}</p>
              <small className="muted-line">Semaine se terminant le {shortDay(digest.date)}.</small>
            </section>
          )}
        </div>

        <aside className="terminal-aside">
          {signals.length > 0 && (
            <section className="panel terminal-panel" aria-labelledby="signals-title">
              <div className="panel-heading">
                <h2 id="signals-title">Signaux</h2>
                <span className="panel-note">Règles explicables, pas des conseils</span>
              </div>
              <ul className="signal-list">
                {signals.map((signal) => {
                  const top = [...signal.reasons].filter((reason) => reason.effect !== 0).sort((a, b) => Math.abs(b.effect) - Math.abs(a.effect))[0]
                    ?? signal.reasons.find((reason) => reason.rule === "locked");
                  return (
                    <li key={signal.instrument_id}>
                      <a href={routeHref({ page: "holding", instrumentId: signal.instrument_id })}><strong>{signal.symbol}</strong> {signal.name}</a>
                      <span />
                      <StatusPill status={signal.status} />
                      {top && <small>{frenchDates(top.text)}</small>}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}

          <section className="panel terminal-panel" aria-labelledby="exposure-title">
            <div className="panel-heading"><h2 id="exposure-title">Exposition</h2></div>
            {!portfolio || portfolio.exposure.length === 0 ? <div className="chart-empty">Aucune position valorisée.</div> : (
              <ul className="allocation-list">
                {portfolio.exposure.map((item, index) => {
                  const pct = num(item.weight_pct) ?? 0;
                  return (
                    <li className="allocation-item" key={item.group}>
                      <div className="allocation-label">
                        <span className={`ticker-dot dot-${index % 5}`} aria-hidden="true">{item.name.slice(0, 1)}</span>
                        <strong>{item.name}</strong>
                        <span>{weight(item.weight_pct)}</span>
                      </div>
                      <div className="allocation-track" aria-hidden="true"><div className={`allocation-fill fill-${index % 5}`} style={{ width: `${pct}%` }} /></div>
                      {pct > CONCENTRATION_PCT && <small className="negative">Concentration au-dessus de {CONCENTRATION_PCT} %</small>}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </aside>
      </div>

      {portfolio && portfolio.accounts.length > 0 && (
        <section className="account-grid" aria-label="Comptes">
          {portfolio.accounts.map((account) => <AccountCard key={account.id} account={account} />)}
        </section>
      )}
    </>
  );
}

function AccountCard({ account }: { account: AccountSummary }) {
  const titleId = `account-${account.id}`;
  return (
    <article className="panel account-card" aria-labelledby={titleId}>
      <h3 id={titleId}>{account.name}</h3>
      <strong className="account-value">{money(account.value)}</strong>
      <dl>
        <div><dt>Investi</dt><dd>{money(account.invested)}</dd></div>
        <div><dt>Latente</dt><dd className={trendClass(account.unrealised)}>{signedMoney(account.unrealised)}</dd></div>
        <div><dt>Réalisée</dt><dd className={trendClass(account.realised)}>{signedMoney(account.realised)}</dd></div>
        <div><dt>Dividendes</dt><dd>{money(account.dividends)}</dd></div>
        {account.cash !== null && <div><dt>Liquidités</dt><dd>{money(account.cash)}</dd></div>}
      </dl>
    </article>
  );
}

export function priceNote(position: Position): string {
  if (position.missing === "no_price") return "Pas encore de cours";
  if (position.missing === "no_nav") return "Valeur liquidative à saisir";
  return position.value_is_estimate ? `estimation au ${position.price_date ? shortDay(position.price_date) : "—"}` : position.price_date ? shortDay(position.price_date) : "";
}

function PositionRow({ position, accountName }: { position: Position; accountName: string }) {
  return (
    <tr>
      <th scope="row">
        <a className="company-cell" href={routeHref({ page: "holding", instrumentId: position.instrument_id })}>
          <span className="company-avatar" aria-hidden="true">{position.symbol.slice(0, 1)}</span>
          <span><strong>{position.symbol}</strong><small>{position.name}</small></span>
        </a>
      </th>
      <td>{accountName}</td>
      <td>{quantity(position.quantity)}{num(position.locked_quantity) ? <small className="cell-sub">dont {quantity(position.locked_quantity)} bloquées</small> : null}</td>
      <td>{money(position.pmp)}</td>
      <td>{money(position.price)}<small className="cell-sub">{priceNote(position)}</small></td>
      <td>{money(position.value)}</td>
      <td className={trendClass(position.unrealised)}>{signedMoney(position.unrealised)}</td>
      <td>{money(position.net_if_sold)}{position.tax_if_sold && <small className="cell-sub">impôt estimé {money(position.tax_if_sold)}</small>}</td>
    </tr>
  );
}
