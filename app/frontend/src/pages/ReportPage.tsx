import { useEffect, useState } from "react";
import { errorMessage, feeLabels, request, type FeeKind, type MonthlyReport, type YearlyReport } from "../api";
import MonthBars from "../components/MonthBars";
import { money, num, signedMoney, today, trendClass, weight } from "../format";
import { shiftMonth } from "../months";

const FEE_KINDS = Object.keys(feeLabels) as FeeKind[];

/** "#/report?mois=2026-11" opens that month (link of the push notification); else the last full month. */
function initialMonth(): string {
  const asked = /[?&]mois=(\d{4})-(0[1-9]|1[0-2])/.exec(window.location.hash);
  // Rebuilt from numbers so nothing else from the address reaches the API path.
  return asked ? shiftMonth(`${Number(asked[1])}-${Number(asked[2])}`, 0) : shiftMonth(today().slice(0, 7), -1);
}

/** Bilan of a month or a year (ADR 0027, 0030): net worth, market move, dividends, savings and fees, without AI. */
export default function ReportPage({ version }: { version: number }) {
  const [span, setSpan] = useState<"month" | "year">("month");
  const [month, setMonth] = useState(initialMonth);
  const [year, setYear] = useState(() => Number(today().slice(0, 4)));
  const [report, setReport] = useState<MonthlyReport | YearlyReport | null>(null);
  const [error, setError] = useState("");
  const yearly = span === "year";
  const path = yearly ? `yearly?year=${year}` : `monthly?month=${month}`;
  const running = yearly ? year >= Number(today().slice(0, 4)) : month >= today().slice(0, 7);
  const period = yearly ? "cette année" : "ce mois-ci";

  useEffect(() => {
    let cancelled = false;
    setReport(null);
    setError("");
    request<MonthlyReport | YearlyReport>(`/api/reports/${path}`).then((data) => { if (!cancelled) setReport(data); })
      .catch((failure) => { if (!cancelled) setError(errorMessage(failure, "Le bilan n'a pas pu être chargé.")); });
    return () => { cancelled = true; };
  }, [path, version]);

  function move(step: number) {
    if (yearly) setYear((value) => value + step);
    else setMonth((value) => shiftMonth(value, step));
  }

  const largest = Math.max(1, ...(report?.cash.top_spending ?? []).map((line) => Math.abs(num(line.amount) ?? 0)));

  return (
    <>
      <section className="page-heading">
        <div>
          <p className="eyebrow">{yearly ? "Bilan annuel" : "Bilan mensuel"}</p>
          <h1>{report ? report.label.charAt(0).toUpperCase() + report.label.slice(1) : "Bilan"}</h1>
          <p className="subtitle">Calculé à partir de vos données, sans texte généré.{running ? (yearly ? " L'année en cours s'arrête à aujourd'hui." : " Le mois en cours n'est pas terminé.") : ""}</p>
        </div>
        <div className="inline-filter">
          <div className="segmented" role="group" aria-label="Durée du bilan">
            <button type="button" className={yearly ? undefined : "active"} aria-pressed={!yearly} onClick={() => setSpan("month")}>Mois</button>
            <button type="button" className={yearly ? "active" : undefined} aria-pressed={yearly} onClick={() => { setYear(Number(month.slice(0, 4))); setSpan("year"); }}>Année</button>
          </div>
          <button type="button" className="icon-button step" onClick={() => move(-1)} aria-label={yearly ? "Année précédente" : "Mois précédent"}>‹</button>
          <button type="button" className="icon-button step" onClick={() => move(1)} disabled={running} aria-label={yearly ? "Année suivante" : "Mois suivant"}>›</button>
          <button type="button" className="button button-quiet button-small" onClick={() => window.print()}>Imprimer</button>
        </div>
      </section>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {!report && !error && <div className="table-state">Chargement…</div>}

      {report && (
        <>
          <section className="stat-grid" aria-label={yearly ? "L'année en chiffres" : "Le mois en chiffres"}>
            <article className="stat-card stat-primary">
              <span className="stat-label">{yearly ? "Patrimoine net fin d'année" : "Patrimoine net fin de mois"}</span>
              <strong>{money(report.net_worth.end)}</strong>
              <small className={trendClass(report.net_worth.change)}>
                {signedMoney(report.net_worth.change)} {yearly ? "sur l'année" : "sur le mois"}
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
              <small>{report.cash.savings_rate_pct == null ? `Aucun revenu bancaire ${period}` : `Taux d'épargne ${weight(report.cash.savings_rate_pct)}`}</small>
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

          {"months" in report && (
            <section className="panel report-months" aria-labelledby="report-months-title">
              <div className="panel-heading"><h2 id="report-months-title">Mois par mois</h2><span className="panel-note">Choisissez un mois pour ouvrir son bilan</span></div>
              <MonthBars label="Revenus et dépenses par mois" months={report.months.filter((item) => item.month <= today().slice(0, 7))}
                onSelect={(chosen) => { setMonth(chosen); setSpan("month"); }} />
            </section>
          )}

          <div className="report-grid">
            <section className="panel" aria-labelledby="report-cash-title">
              <div className="panel-heading"><h2 id="report-cash-title">Revenus et dépenses</h2></div>
              <p className="cash-summary">Revenus <strong className="positive">{money(report.cash.income)}</strong> · Dépenses <strong>{money(report.cash.spending)}</strong> <small>(hors virements internes)</small></p>
              {report.cash.top_spending.length === 0 ? <p className="muted-line">Aucune dépense classée {period}.</p> : (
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
              <div className="panel-heading"><h2 id="report-movers-title">{yearly ? "Valeurs de l'année" : "Valeurs du mois"}</h2></div>
              {report.movers.up.length === 0 && report.movers.down.length === 0 ? <p className="muted-line">Pas assez de cours {period} pour comparer vos actions.</p> : (
                <ul className="plain-list">
                  {[...report.movers.up, ...report.movers.down].map((move) => (
                    <li key={move.instrument_id}><strong>{move.symbol}</strong> {move.name} <span className={trendClass(move.change_pct)}>{num(move.change_pct)! > 0 ? "+" : ""}{weight(move.change_pct)}</span></li>
                  ))}
                </ul>
              )}
            </section>

            <section className="panel" aria-labelledby="report-dividends-title">
              <div className="panel-heading"><h2 id="report-dividends-title">Dividendes reçus</h2></div>
              {report.dividends.lines.length === 0 ? <p className="muted-line">Aucun dividende {period}.</p> : (
                <ul className="plain-list">
                  {report.dividends.lines.map((line, index) => <li key={`${line.date}-${index}`}>{line.date.slice(8, 10)}/{line.date.slice(5, 7)} · <strong>{line.symbol ?? "—"}</strong> · {money(line.net)}</li>)}
                </ul>
              )}
            </section>

            <section className="panel" aria-labelledby="report-fees-title">
              <div className="panel-heading"><h2 id="report-fees-title">Frais payés</h2></div>
              {num(report.fees.total) === 0 ? <p className="muted-line">Aucun frais {period}.</p> : (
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
