import { useEffect } from "react";
import type { AppState } from "../App";
import AllocationPanel from "../components/AllocationPanel";
import NetWorthPanel, { useBalanceHistory } from "../components/NetWorthPanel";
import TodoPanel from "../components/TodoPanel";
import { longDay, money, ratio, signedMoney, today, trendClass } from "../format";
import { routeHref } from "../router";

/** Accueil (ADR 0029): the whole net worth first, then what needs the owner. */
export default function HomePage({ portfolio, performance, instruments, version, reload, openNavDialog }: AppState) {
  const evolution = useBalanceHistory();
  const { load } = evolution;
  // Saved data changes the curve too; the first load is the hook's own.
  useEffect(() => { if (version > 1) void load(); }, [version, load]);

  // Groups that hold at least one account (empty seeded groups stay out of the way).
  const groups = (portfolio?.groups ?? []).filter((group) => group.accounts.length > 0);
  const totals = portfolio?.totals;

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Votre patrimoine</h1>
          <p className="subtitle">{longDay(today())}</p>
        </div>
      </section>

      {portfolio && groups.length === 0 ? (
        <section className="panel empty-state">
          <h2>Aucun compte pour l'instant</h2>
          <p>Reliez une banque, créez un compte à la main ou importez un relevé : votre patrimoine et son évolution s'affichent ici.</p>
          <a className="button button-primary" href={routeHref({ page: "accounts" })}>Ouvrir Comptes</a>
        </section>
      ) : <NetWorthPanel amount={portfolio?.net_worth ?? null} incomplete={portfolio?.net_worth_incomplete ?? false} evolution={evolution} />}

      {groups.length > 0 && (
        <section className="group-totals" aria-label="Patrimoine par regroupement">
          {groups.map((group) => (
            <article className="stat-card" key={group.id} aria-label={group.name}>
              <span className="stat-label">{group.name}</span>
              <strong>{money(group.amount)}</strong>
              <small>
                {group.incomplete ? <span className="status-pill warn">Incomplet</span>
                  : group.in_net_worth ? `${group.accounts.length} compte${group.accounts.length > 1 ? "s" : ""}` : "Hors patrimoine"}
              </small>
            </article>
          ))}
        </section>
      )}

      <TodoPanel version={version} onRefreshed={reload} instruments={instruments} openNavDialog={openNavDialog} />

      {portfolio && portfolio.positions.length > 0 && (
        <section className="panel" aria-labelledby="placements-title">
          <div className="panel-heading">
            <h2 id="placements-title">Placements</h2>
            <a className="button button-quiet button-small" href={routeHref({ page: "portfolio" })}>Voir le détail</a>
          </div>
          <dl className="returns">
            <div><dt>Valeur totale</dt><dd>{money(totals?.value)} {totals?.incomplete && <span className="status-pill warn">Incomplet</span>}</dd></div>
            <div><dt>Plus-value latente</dt><dd className={trendClass(totals?.unrealised)}>{signedMoney(totals?.unrealised)}</dd></div>
            <div><dt>Rendement annualisé</dt><dd className={trendClass(performance?.xirr)}>{ratio(performance?.xirr)}</dd></div>
          </dl>
        </section>
      )}

      <AllocationPanel version={version} />
    </>
  );
}
