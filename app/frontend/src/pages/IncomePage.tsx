import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage, eventLabels, feeLabels, request, type FeeKind, type Fees, type Income } from "../api";
import CardTable from "../components/CardTable";
import { useCanEdit } from "../auth/currentUser";
import { money, num, shortDay, today, weight } from "../format";

const FEE_KINDS = Object.keys(feeLabels) as FeeKind[];
const MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];

/** "0,35" or "0.35" typed by the owner, sent as "0.35" (percent per year). */
function parseRate(text: string): string | null {
  const cleaned = text.replace(/[\s%]/g, "").replace(",", ".");
  return /^\d{1,2}(\.\d{1,4})?$/.test(cleaned) && Number(cleaned) <= 10 ? cleaned : null;
}

function showRate(value: string | null): string {
  return value == null ? "" : String(num(value)).replace(".", ",");
}

/**
 * Revenus et frais (ADR 0027): dividends received and expected, yield on cost,
 * then what the portfolio costs (fees paid, estimated ongoing charges of funds).
 */
export default function IncomePage({ version, onChanged }: { version: number; onChanged: () => Promise<void> }) {
  const canEdit = useCanEdit();
  const currentYear = Number(today().slice(0, 4));
  const [year, setYear] = useState(currentYear);
  const [income, setIncome] = useState<Income | null>(null);
  const [fees, setFees] = useState<Fees | null>(null);
  const [rates, setRates] = useState<Record<number, string>>({});
  // The rates last received, so a refresh never wipes a rate being typed.
  const received = useRef<Record<number, string>>({});
  const [error, setError] = useState("");

  const load = useCallback(() => {
    request<Income>(`/api/income?year=${year}`).then(setIncome)
      .catch((failure) => setError(errorMessage(failure, "Les revenus n'ont pas pu être chargés.")));
    request<Fees>(`/api/fees?year=${year}`).then((data) => {
      setFees(data);
      const fresh: Record<number, string> = Object.fromEntries(data.funds.map((fund) => [fund.instrument_id, showRate(fund.ongoing_charges_pct)]));
      setRates((current) => Object.fromEntries(Object.entries(fresh).map(([id, value]) => {
        const typed = current[Number(id)];
        return [id, typed !== undefined && typed !== (received.current[Number(id)] ?? "") ? typed : value];
      })));
      received.current = fresh;
    }).catch((failure) => setError(errorMessage(failure, "Les frais n'ont pas pu être chargés.")));
  }, [year]);

  useEffect(() => { load(); }, [load, version]);

  async function saveRate(instrumentId: number, current: string | null) {
    const text = (rates[instrumentId] ?? "").trim();
    const previous = showRate(current);
    if (text === previous) return;
    const rate = text === "" ? null : parseRate(text);
    if (text !== "" && rate === null) {
      setError("Saisissez les frais courants en pourcentage par an, par exemple 0,35.");
      return;
    }
    setError("");
    try {
      await request(`/api/instruments/${instrumentId}`, { method: "PATCH", body: JSON.stringify({ ongoing_charges_pct: rate }) });
      load();
      await onChanged();
    } catch (failure) {
      setError(errorMessage(failure, "Les frais courants n'ont pas pu être enregistrés."));
    }
  }

  const largest = Math.max(1, ...(income?.months ?? []).map((month) => num(month.net) ?? 0));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Revenus et frais</h1>
          <p className="subtitle">Ce que vos placements vous versent, et ce qu'ils vous coûtent.</p>
        </div>
        <div className="inline-filter">
          <button type="button" className="icon-button step" onClick={() => setYear((value) => value - 1)} aria-label="Année précédente">‹</button>
          <strong aria-live="polite">{year}</strong>
          <button type="button" className="icon-button step" onClick={() => setYear((value) => value + 1)} disabled={year >= currentYear} aria-label="Année suivante">›</button>
        </div>
      </section>
      {error && <div className="alert" role="alert"><span>{error}</span><button type="button" onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}

      <section className="stat-grid" aria-label="Dividendes">
        <article className="stat-card stat-primary">
          <span className="stat-label">Dividendes nets {year}</span>
          <strong>{income ? money(income.received.net) : "…"}</strong>
          <small>{income ? `${income.received.count} versement${income.received.count > 1 ? "s" : ""} · brut ${money(income.received.gross)}` : ""}</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">12 derniers mois</span>
          <strong>{income ? money(income.last_12m_net) : "…"}</strong>
          <small>Net de retenues</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">12 prochains mois (estimé)</span>
          <strong>{income ? money(income.next_12m_net) : "…"}</strong>
          <small>Dernier dividende × quantité détenue</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Retenues à la source {year}</span>
          <strong>{income ? money(income.received.withholding) : "…"}</strong>
          <small>{income && num(income.received.reinvested) ? `Dont réinvesti : ${money(income.received.reinvested)}` : "Prélèvements sur dividendes"}</small>
        </article>
      </section>

      <section className="panel" aria-labelledby="income-months-title">
        <div className="panel-heading"><h2 id="income-months-title">Dividendes par mois</h2></div>
        {!income ? <div className="table-state">Chargement…</div> : num(income.received.net) === 0 ? (
          <div className="empty-state"><p>Aucun dividende reçu en {year}. Ils apparaissent dès qu'une opération « Dividende » est saisie ou importée.</p></div>
        ) : (
          <ul className="category-summary" aria-label={`Dividendes nets par mois en ${year}`}>
            {income.months.map((month, index) => (
              <li key={month.month}>
                <span>{MONTHS[index]}</span>
                <span className="category-bar" aria-hidden="true"><span style={{ width: `${((num(month.net) ?? 0) / largest) * 100}%` }} /></span>
                <strong>{num(month.net) ? money(month.net) : "—"}</strong>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="panel holdings-panel" aria-labelledby="income-holdings-title">
        <div className="panel-heading holdings-heading">
          <h2 id="income-holdings-title">Rendement par valeur</h2>
          <span className="panel-note">Rendement sur coût = dividendes des 12 derniers mois ÷ montant investi</span>
        </div>
        {!income ? <div className="table-state">Chargement…</div> : income.holdings.length === 0 ? (
          <div className="empty-state"><p>Aucune valeur détenue n'a versé de dividende sur les 12 derniers mois.</p></div>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Rendement par valeur (défilement)">
            <CardTable>
              <thead>
                <tr><th scope="col">Valeur</th><th scope="col">Compte</th><th scope="col">{year}</th><th scope="col">12 derniers mois</th><th scope="col">12 prochains mois</th><th scope="col">Rendement sur coût</th><th scope="col">Rendement actuel</th></tr>
              </thead>
              <tbody>
                {income.holdings.map((line) => (
                  <tr key={`${line.account_id}-${line.instrument_id}`}>
                    <td><strong>{line.symbol}</strong><small className="cell-sub">{line.name}</small></td>
                    <td>{line.account ?? "—"}</td>
                    <td>{money(line.year_net)}</td>
                    <td>{money(line.last_12m_net)}</td>
                    <td>{money(line.next_12m_net)}</td>
                    <td>{weight(line.yield_on_cost_pct, 2)}</td>
                    <td>{weight(line.yield_pct, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </CardTable>
          </div>
        )}
      </section>

      {income && (income.upcoming_events.length > 0 || income.expected.length > 0) && (
        <section className="panel" aria-labelledby="income-next-title">
          <div className="panel-heading"><h2 id="income-next-title">À venir</h2></div>
          <ul className="plain-list">
            {income.upcoming_events.map((event) => (
              <li key={`${event.kind}-${event.instrument_id}-${event.date}`}>
                <strong>{shortDay(event.date)}</strong> · {event.symbol} · {eventLabels[event.kind] ?? event.kind}
              </li>
            ))}
            {income.expected.slice(0, 6).map((item) => (
              <li key={`expected-${item.account_id}-${item.instrument_id}-${item.date}`}>
                <strong>Vers le {shortDay(item.date)}</strong> · {item.symbol} · environ {money(item.net)} <small>(estimé d'après le versement de l'an dernier)</small>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="page-heading subheading-block">
        <div><h2>Frais</h2><p className="subtitle">Payés en {year}, et estimés pour les fonds que vous détenez.</p></div>
      </section>

      <section className="stat-grid" aria-label="Frais">
        <article className="stat-card stat-primary">
          <span className="stat-label">Frais payés {year}</span>
          <strong>{fees ? money(fees.paid.total) : "…"}</strong>
          <small>Courtage, taxes, retenues, tenue de compte</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Frais courants des fonds (par an)</span>
          <strong>{fees ? money(fees.ongoing_charges_yearly) : "…"}</strong>
          <small>{fees?.missing_charges.length ? <span className="status-pill warn">Taux à saisir pour {fees.missing_charges.length} fonds</span> : "Prélevés dans la valeur liquidative"}</small>
        </article>
        <article className="stat-card">
          <span className="stat-label">Sur {fees?.ongoing_charges_horizon.years ?? 10} ans à ce rythme</span>
          <strong>{fees ? money(fees.ongoing_charges_horizon.amount) : "…"}</strong>
          <small>Sans compter la croissance des encours</small>
        </article>
      </section>

      <section className="panel" aria-labelledby="fees-kinds-title">
        <div className="panel-heading"><h2 id="fees-kinds-title">Détail des frais payés</h2></div>
        {!fees ? <div className="table-state">Chargement…</div> : num(fees.paid.total) === 0 ? (
          <div className="empty-state"><p>Aucun frais enregistré en {year}.</p></div>
        ) : (
          <div className="table-scroll flat scroll-x">
            <CardTable className="users-table">
              <thead><tr><th scope="col">Compte</th>{FEE_KINDS.map((kind) => <th scope="col" key={kind}>{feeLabels[kind]}</th>)}<th scope="col">Total</th></tr></thead>
              <tbody>
                {fees.accounts.map((line) => (
                  <tr key={line.account_id}>
                    <td>{line.name ?? "—"}</td>
                    {FEE_KINDS.map((kind) => <td key={kind}>{num(line[kind]) ? money(line[kind]) : "—"}</td>)}
                    <td><strong>{money(line.total)}</strong></td>
                  </tr>
                ))}
              </tbody>
            </CardTable>
          </div>
        )}
      </section>

      <section className="panel" aria-labelledby="fees-funds-title">
        <div className="panel-heading">
          <div>
            <h2 id="fees-funds-title">Frais courants des fonds</h2>
            <p className="panel-note">Le taux (TER ou « frais courants ») figure dans le DIC du fonds. {canEdit ? "Saisissez-le ici ; " : ""}l'estimation est valeur × taux.</p>
          </div>
        </div>
        {!fees ? <div className="table-state">Chargement…</div> : fees.funds.length === 0 ? (
          <div className="empty-state"><p>Aucun fonds détenu.</p></div>
        ) : (
          <div className="table-scroll flat scroll-x">
            <CardTable className="users-table">
              <thead><tr><th scope="col">Fonds</th><th scope="col">Valeur</th><th scope="col">Frais courants (%/an)</th><th scope="col">Coût par an</th></tr></thead>
              <tbody>
                {fees.funds.map((fund) => (
                  <tr key={fund.instrument_id}>
                    <td><strong>{fund.symbol}</strong><small className="cell-sub">{fund.name}</small></td>
                    <td>{fund.incomplete ? <span className="status-pill warn">Incomplet</span> : money(fund.value)}</td>
                    <td>
                      {canEdit ? (
                        <input className="rate-input" inputMode="decimal" aria-label={`Frais courants de ${fund.name} en pourcentage par an`}
                          placeholder="ex. 0,35" value={rates[fund.instrument_id] ?? ""}
                          onChange={(event) => setRates((current) => ({ ...current, [fund.instrument_id]: event.target.value }))}
                          onBlur={() => void saveRate(fund.instrument_id, fund.ongoing_charges_pct)}
                          onKeyDown={(event) => { if (event.key === "Enter") (event.target as HTMLInputElement).blur(); }} />
                      ) : weight(fund.ongoing_charges_pct, 2)}
                    </td>
                    <td>{fund.yearly == null ? "—" : money(fund.yearly)}</td>
                  </tr>
                ))}
              </tbody>
            </CardTable>
          </div>
        )}
      </section>
    </>
  );
}
