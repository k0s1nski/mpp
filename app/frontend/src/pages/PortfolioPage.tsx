import { useEffect, useState } from "react";
import type { AppState } from "../App";
import { describeRegeneration, request, type AccountSummary, type GeneratedText, type Instrument, type Position } from "../api";
import LineChart from "../components/LineChart";
import { StatusPill } from "../components/SignalCard";
import TodoPanel from "../components/TodoPanel";
import AllocationPanel from "../components/AllocationPanel";
import { longDay, money, num, quantity, ratio, signedMoney, today, trendClass, weight } from "../format";
import { useBackgroundTask } from "../hooks/useBackgroundTask";
import { routeHref } from "../router";
import { useCanEdit } from "../auth/currentUser";

/** Default concentration threshold of the signals (spec §5.4). */
const CONCENTRATION_PCT = 15;

export default function PortfolioPage({ portfolio, performance, accounts, instruments, signals, loading, version, reload, openDialog, openNavDialog }: AppState) {
  const canEdit = useCanEdit();
  const [digest, setDigest] = useState<GeneratedText | null>(null);
  const regenerate = useBackgroundTask({
    startPath: "/api/collection/explanations",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: (task) => describeRegeneration(task, "portfolio"),
    onFinished: reload,
  });
  const collection = useBackgroundTask({
    startPath: "/api/collection/run",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: () => "Données actualisées.",
    onFinished: reload,
  });
  useEffect(() => { request<GeneratedText | null>("/api/portfolio/digest").then(setDigest).catch(() => setDigest(null)); }, [version]);
  const positions = portfolio?.positions ?? [];
  const totals = portfolio?.totals;
  // Groups that hold at least one account (empty seeded groups stay out of the way).
  const groups = (portfolio?.groups ?? []).filter((group) => group.accounts.length > 0);
  const show = (value: string) => (loading ? "…" : value);
  const accountName = (id: number) => accounts.find((item) => item.id === id)?.name ?? "";
  const missingNav = positions.find((position) => position.missing === "no_nav");
  const missingPrice = positions.find((position) => position.missing === "no_price");
  const suggestedSignal = signals.find((signal) => signal.status !== "neutral");

  return (
    <>
      <section className="page-heading">
        <div>
          <p className="eyebrow">EUR · Marchés suivis</p>
          <h1>Votre portefeuille</h1>
          <p className="subtitle">{longDay(today())}</p>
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

      <TodoPanel version={version} onRefreshed={reload} />

      {groups.length > 0 && (
        <section className="group-totals" aria-label="Patrimoine par regroupement">
          <article className="stat-card stat-primary">
            <span className="stat-label">Patrimoine net</span>
            <strong>{show(money(portfolio?.net_worth ?? null))}</strong>
            <small>{portfolio?.net_worth_incomplete ? <span className="status-pill warn">Incomplet</span> : "Somme des regroupements comptés"}</small>
          </article>
          {groups.map((group) => (
            <article className="stat-card" key={group.id} aria-label={group.name}>
              <span className="stat-label">{group.name}</span>
              <strong>{show(money(group.amount))}</strong>
              <small>
                {group.incomplete ? <span className="status-pill warn">Incomplet</span>
                  : group.in_net_worth ? `${group.accounts.length} compte${group.accounts.length > 1 ? "s" : ""}` : "Hors patrimoine"}
              </small>
            </article>
          ))}
        </section>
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

      <div className="terminal-grid">
        <aside className="terminal-aside">
          <NextStep
            loading={loading}
            positions={positions}
            instruments={instruments}
            suggestedSignal={suggestedSignal}
            collection={collection}
            openNavDialog={openNavDialog}
          />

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
                      {top && <small>{top.text}</small>}
                    </li>
                  );
                })}
              </ul>
            </section>
          )}

          {digest && (
            <section className="panel ai-text terminal-panel" aria-labelledby="digest-title">
              <div className="panel-heading"><h2 id="digest-title">Résumé de la semaine</h2><span className="status-pill">Texte généré par IA</span></div>
              <p>{digest.text}</p>
              <small className="muted-line">Semaine se terminant le {digest.date}.</small>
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

          {portfolio && portfolio.accounts.length > 0 && (
            <section className="terminal-accounts" aria-label="Comptes">
              {portfolio.accounts.map((account) => <AccountCard key={account.id} account={account} />)}
            </section>
          )}
        </aside>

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

          <section className="panel holdings-panel terminal-panel" aria-labelledby="holdings-title">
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
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr><th scope="col">Valeur</th><th scope="col">Compte</th><th scope="col">Quantité</th><th scope="col">PMP</th><th scope="col">Cours</th><th scope="col">Montant</th><th scope="col">Plus-value</th><th scope="col">Net si vendu</th></tr>
                  </thead>
                  <tbody>
                    {positions.map((position) => <PositionRow key={`${position.account_id}-${position.instrument_id}`} position={position} accountName={accountName(position.account_id)} />)}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </div>

      <AllocationPanel version={version} />
    </>
  );
}

function NextStep({
  loading,
  positions,
  instruments,
  suggestedSignal,
  collection,
  openNavDialog,
}: {
  loading: boolean;
  positions: Position[];
  instruments: Instrument[];
  suggestedSignal: AppState["signals"][number] | undefined;
  collection: ReturnType<typeof useBackgroundTask>;
  openNavDialog: AppState["openNavDialog"];
}) {
  const canEdit = useCanEdit();
  const missingNav = positions.find((position) => position.missing === "no_nav");
  const missingPrice = positions.find((position) => position.missing === "no_price");
  const fund = missingNav && instruments.find((instrument) => instrument.id === missingNav.instrument_id && instrument.kind === "fund");

  return (
    <section className="next-step" aria-labelledby="next-step-title">
      <div className="next-step-kicker"><span className="next-step-indicator" aria-hidden="true" /> À TRAITER EN PRIORITÉ</div>
      {loading ? (
        <>
          <h2 id="next-step-title">Votre prochaine étape</h2>
          <p className="next-step-copy">Chargement des données du portefeuille…</p>
        </>
      ) : missingNav ? (
        <>
          <h2 id="next-step-title">Saisir la valeur liquidative du {missingNav.symbol}</h2>
          <p className="next-step-copy">Aucune valeur n’est enregistrée pour cette position. Saisissez celle de votre dernier relevé pour compléter l’estimation.</p>
          {fund
            ? canEdit && <button className="next-step-action" onClick={() => openNavDialog(fund)}>Saisir une valeur <span aria-hidden="true">→</span></button>
            : <a className="next-step-action" href={routeHref({ page: "transactions" })}>Ouvrir les opérations <span aria-hidden="true">→</span></a>}
        </>
      ) : missingPrice ? (
        <>
          <h2 id="next-step-title">Cours manquant pour {missingPrice.symbol}</h2>
          <p className="next-step-copy">Cette position ne peut pas être valorisée. Lancez une collecte pour tenter de récupérer son cours.</p>
          {canEdit && (
            <button className="next-step-action" disabled={collection.running} onClick={() => void collection.start({ instrument_id: null })}>
              {collection.running ? "Actualisation…" : "Actualiser les données"} <span aria-hidden="true">→</span>
            </button>
          )}
        </>
      ) : suggestedSignal ? (
        <>
          <h2 id="next-step-title">Consulter le signal de {suggestedSignal.symbol}</h2>
          <p className="next-step-copy">Une règle de suivi est déclenchée. Consultez les raisons et les données de la position avant toute décision.</p>
          <a className="next-step-action" href={routeHref({ page: "holding", instrumentId: suggestedSignal.instrument_id })}>Voir les détails <span aria-hidden="true">→</span></a>
        </>
      ) : (
        <>
          <h2 id="next-step-title">Aucune action prioritaire</h2>
          <p className="next-step-copy">{positions.length ? "Aucune donnée ne manque et aucun signal prioritaire n’est déclenché." : "Ajoutez vos premières opérations pour afficher le suivi de vos positions."}</p>
        </>
      )}
      {collection.running && <p className="next-step-feedback" role="status">Collecte des cours, actualités et signaux en cours…</p>}
      {!collection.running && collection.outcome && <p className={`next-step-feedback ${collection.outcome.kind}`} role="status">{collection.outcome.message}</p>}
      {!loading && <p className="next-step-foot">Les signaux sont des aides à la décision, pas des conseils en investissement.</p>}
    </section>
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
  return position.value_is_estimate ? `estimation au ${position.price_date}` : position.price_date ?? "";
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
