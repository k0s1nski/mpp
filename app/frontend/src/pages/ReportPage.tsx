import { useEffect, useState } from "react";
import { errorMessage, feeLabels, request, type FeeKind, type MonthlyReport } from "../api";
import { money, num, signedMoney, today, trendClass, weight } from "../format";

const FEE_KINDS = Object.keys(feeLabels) as FeeKind[];

function shiftMonth(month: string, step: number): string {
  const [year, number] = month.split("-").map(Number);
  const date = new Date(year, number - 1 + step, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

/** "#/report?mois=2026-11" opens that month (link of the push notification); else the last full month. */
function initialMonth(): string {
  const asked = /[?&]mois=(\d{4})-(0[1-9]|1[0-2])/.exec(window.location.hash);
  // Rebuilt from numbers so nothing else from the address reaches the API path.
  return asked ? shiftMonth(`${Number(asked[1])}-${Number(asked[2])}`, 0) : shiftMonth(today().slice(0, 7), -1);
}

/** Bilan du mois (ADR 0027): net worth, market move, dividends, savings and fees, computed without AI. */
export default function ReportPage({ version }: { version: number }) {
  const [month, setMonth] = useState(initialMonth);
  const [report, setReport] = useState<MonthlyReport | null>(null);
  const [error, setError] = useState("");
  const current = today().slice(0, 7);

  useEffect(() => {
    setReport(null);
    setError("");
    request<MonthlyReport>(`/api/reports/monthly?month=${month}`).then(setReport)
      .catch((failure) => setError(errorMessage(failure, "Le bilan n'a pas pu être chargé.")));
  }, [month, version]);

  const largest = Math.max(1, ...(report?.cash.top_spending ?? []).map((line) => Math.abs(num(line.amount) ?? 0)));

  return (
    <>
      <section className="page-heading">
        <div>
          <p className="eyebrow">Bilan mensuel</p>
          <h1>{report ? report.label.charAt(0).toUpperCase() + report.label.slice(1) : "Bilan"}</h1>
          <p className="subtitle">Calculé à partir de vos données, sans texte généré.{month === current ? " Le mois en cours n'est pas terminé." : ""}</p>
        </div>
        <div className="inline-filter">
          <button type="button" className="icon-button" onClick={() => setMonth((value) => shiftMonth(value, -1))} aria-label="Mois précédent">‹</button>
          <button type="button" className="icon-button" onClick={() => setMonth((value) => shiftMonth(value, 1))} disabled={month >= current} aria-label="Mois suivant">›</button>
          <button type="button" className="button button-quiet button-small" onClick={() => window.print()}>Imprimer</button>
        </div>
      </section>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {!report && !error && <div className="table-state">Chargement…</div>}

      {report && (
        <>
          <section className="stat-grid" aria-label="Le mois en chiffres">
            <article className="stat-card stat-primary">
              <span className="stat-label">Patrimoine net fin de mois</span>
              <strong>{money(report.net_worth.end)}</strong>
              <small className={trendClass(report.net_worth.change)}>
                {signedMoney(report.net_worth.change)} sur le mois
                {report.net_worth.incomplete && <> <span className="status-pill warn">Incomplet</span></>}
              </small>
            </article>
            <article className="stat-card">
              <span className="stat-label">Effet des marchés</span>
              <strong className={trendClass(report.securities.market_change)}>{signedMoney(report.securities.market_change)}</strong>
              <small>Titres : {money(report.securities.start)} → {money(report.securities.end)}, apports nets {signedMoney(report.securities.net_invested)}</small>
            </article>
            <article className="stat-card">
              <span className="stat-label">Épargné</span>
              <strong className={trendClass(report.cash.saved)}>{signedMoney(report.cash.saved)}</strong>
              <small>{report.cash.savings_rate_pct == null ? "Aucun revenu bancaire ce mois-ci" : `Taux d'épargne ${weight(report.cash.savings_rate_pct)}`}</small>
            </article>
            <article className="stat-card">
              <span className="stat-label">Dividendes nets</span>
              <strong>{money(report.dividends.net)}</strong>
              <small>{report.dividends.count} versement{report.dividends.count > 1 ? "s" : ""}</small>
            </article>
          </section>
          {report.net_worth.manual_balances && (
            <p className="muted-line">Les soldes saisis à la main (poches, comptes non reliés) n'ont pas d'historique avant leur premier enregistrement : avant cette date, leur premier montant connu est utilisé.</p>
          )}

          <div className="report-grid">
            <section className="panel" aria-labelledby="report-cash-title">
              <div className="panel-heading"><h2 id="report-cash-title">Revenus et dépenses</h2></div>
              <p className="cash-summary">Revenus <strong className="positive">{money(report.cash.income)}</strong> · Dépenses <strong>{money(report.cash.spending)}</strong> <small>(hors virements internes)</small></p>
              {report.cash.top_spending.length === 0 ? <p className="muted-line">Aucune dépense classée ce mois-ci.</p> : (
                <ul className="category-summary" aria-label="Principales dépenses">
                  {report.cash.top_spending.map((line) => (
                    <li key={line.name}>
                      <span>{line.name}</span>
                      <span className="category-bar" aria-hidden="true"><span style={{ width: `${(Math.abs(num(line.amount) ?? 0) / largest) * 100}%` }} /></span>
                      <strong>{money(line.amount)}</strong>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel" aria-labelledby="report-movers-title">
              <div className="panel-heading"><h2 id="report-movers-title">Valeurs du mois</h2></div>
              {report.movers.up.length === 0 && report.movers.down.length === 0 ? <p className="muted-line">Pas assez de cours ce mois-ci pour comparer vos actions.</p> : (
                <ul className="plain-list">
                  {[...report.movers.up, ...report.movers.down].map((move) => (
                    <li key={move.instrument_id}><strong>{move.symbol}</strong> {move.name} <span className={trendClass(move.change_pct)}>{num(move.change_pct)! > 0 ? "+" : ""}{weight(move.change_pct)}</span></li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel" aria-labelledby="report-dividends-title">
              <div className="panel-heading"><h2 id="report-dividends-title">Dividendes reçus</h2></div>
              {report.dividends.lines.length === 0 ? <p className="muted-line">Aucun dividende ce mois-ci.</p> : (
                <ul className="plain-list">
                  {report.dividends.lines.map((line, index) => <li key={`${line.date}-${index}`}>{line.date.slice(8, 10)}/{line.date.slice(5, 7)} · <strong>{line.symbol ?? "—"}</strong> · {money(line.net)}</li>)}
                </ul>
              )}
            </section>

            <section className="panel" aria-labelledby="report-fees-title">
              <div className="panel-heading"><h2 id="report-fees-title">Frais payés</h2></div>
              {num(report.fees.total) === 0 ? <p className="muted-line">Aucun frais ce mois-ci.</p> : (
                <ul className="plain-list">
                  {FEE_KINDS.filter((kind) => num(report.fees[kind])).map((kind) => <li key={kind}>{feeLabels[kind]} · <strong>{money(report.fees[kind])}</strong></li>)}
                  <li>Total · <strong>{money(report.fees.total)}</strong></li>
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </>
  );
}
