import { useCallback, useEffect, useState } from "react";
import { cashKindLabels, CASH_ACCOUNT_KINDS, errorMessage, request, type Account, type CashMovement, type Category, type CategorySummary } from "../api";
import { useCanEdit } from "../auth/currentUser";
import { money, today } from "../format";
import { askedAccount } from "../router";

function monthLabel(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return new Date(year, number - 1, 1).toLocaleDateString("fr-FR", { month: "long", year: "numeric" });
}

function shiftMonth(month: string, step: number): string {
  const [year, number] = month.split("-").map(Number);
  const date = new Date(year, number - 1 + step, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function lastDay(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return `${month}-${String(new Date(year, number, 0).getDate()).padStart(2, "0")}`;
}

export default function CashflowPage() {
  const canEdit = useCanEdit();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [accountId, setAccountId] = useState(askedAccount);
  const [month, setMonth] = useState(() => today().slice(0, 7));
  const [rows, setRows] = useState<CashMovement[] | null>(null);
  const [summary, setSummary] = useState<CategorySummary | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    request<Account[]>("/api/accounts")
      .then((data) => setAccounts(data.filter((account) => CASH_ACCOUNT_KINDS.includes(account.kind))))
      .catch((failure) => setError(errorMessage(failure, "Les comptes n'ont pas pu être chargés.")));
    request<Category[]>("/api/categories").then(setCategories).catch(() => setCategories([]));
  }, []);

  const load = useCallback(() => {
    const account = accountId ? `&account_id=${accountId}` : "";
    request<CashMovement[]>(`/api/cash-movements?date_from=${month}-01&date_to=${lastDay(month)}${account}`)
      .then(setRows)
      .catch((failure) => { setRows([]); setError(errorMessage(failure, "Les mouvements n'ont pas pu être chargés.")); });
    request<CategorySummary>(`/api/cash-movements/summary?month=${month}${account}`).then(setSummary).catch(() => setSummary(null));
  }, [accountId, month]);

  useEffect(() => {
    setRows(null);
    load();
  }, [load]);

  async function choose(row: CashMovement, value: string) {
    setError("");
    try {
      const result = await request<{ similar_updated: number }>(`/api/cash-movements/${row.id}`, {
        method: "PATCH", body: JSON.stringify({ category_id: value ? Number(value) : null, apply_to_similar: true }),
      });
      setNotice(result.similar_updated > 0
        ? `Classé, ainsi que ${result.similar_updated} mouvement${result.similar_updated > 1 ? "s" : ""} du même tiers. Les prochains le seront aussi.`
        : "Classé. Les prochains mouvements de ce tiers le seront aussi.");
      load();
    } catch (failure) {
      setError(errorMessage(failure, "La catégorie n'a pas pu être enregistrée."));
    }
  }

  const name = (id: number) => accounts.find((account) => account.id === id)?.name ?? "—";
  const spendingLines = (summary?.categories ?? []).filter((line) => !line.is_transfer && Number(line.amount) < 0);
  const largest = Math.max(1, ...spendingLines.map((line) => Math.abs(Number(line.amount))));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Mouvements</h1>
          <p className="subtitle">Carte, virements et prélèvements de vos banques reliées, classés automatiquement.</p>
        </div>
      </section>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {notice && <div className="notice" role="status"><span>{notice}</span><button className="text-button" onClick={() => setNotice("")} aria-label="Fermer le message">×</button></div>}

      <section className="panel" aria-labelledby="budget-title">
        <div className="panel-heading holdings-heading">
          <h2 id="budget-title">Budget de {monthLabel(month)}</h2>
          <div className="inline-filter">
            <button className="icon-button" onClick={() => setMonth((current) => shiftMonth(current, -1))} aria-label="Mois précédent">‹</button>
            <button className="icon-button" onClick={() => setMonth((current) => shiftMonth(current, 1))} disabled={month >= today().slice(0, 7)} aria-label="Mois suivant">›</button>
            <label htmlFor="cash-account">Compte</label>
            <select id="cash-account" value={accountId} onChange={(event) => setAccountId(event.target.value)}>
              <option value="">Tous les comptes</option>
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
            </select>
          </div>
        </div>
        {summary && (
          <>
            <p className="cash-summary">Revenus <strong className="positive">{money(summary.income)}</strong> · Dépenses <strong>{money(summary.spending)}</strong> <small>(hors virements internes et épargne)</small></p>
            {spendingLines.length > 0 && (
              <ul className="category-summary" aria-label="Dépenses par catégorie">
                {spendingLines.map((line) => (
                  <li key={line.category_id ?? "none"}>
                    <span>{line.name ?? "Non classé"}</span>
                    <span className="category-bar" aria-hidden="true"><span style={{ width: `${(Math.abs(Number(line.amount)) / largest) * 100}%` }} /></span>
                    <strong>{money(line.amount)}</strong>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </section>

      <section className="panel holdings-panel" aria-labelledby="cash-title">
        <div className="panel-heading"><h2 id="cash-title">Mouvements du mois</h2></div>
        {rows === null ? <div className="table-state">Chargement…</div> : rows.length === 0 ? (
          <div className="empty-state"><p>Aucun mouvement ce mois-ci. Reliez une banque depuis la page Comptes.</p></div>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Mouvements (défilement)">
            <table>
              <thead>
                <tr><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Libellé</th><th scope="col">Type</th><th scope="col">Catégorie</th><th scope="col">Montant</th></tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{row.booking_date}</td>
                    <td>{name(row.account_id)}</td>
                    <td className="cash-label">{row.label}{row.counterparty && <small className="cell-sub">{row.counterparty}</small>}</td>
                    <td>{cashKindLabels[row.kind]}</td>
                    <td>
                      {canEdit ? (
                        <select className={`category-select ${row.category_source === "user" ? "" : "auto"}`} aria-label={`Catégorie de ${row.label}`}
                          value={row.category_id ?? ""} onChange={(event) => void choose(row, event.target.value)}
                          title={row.category_source === "auto" ? "Classé automatiquement" : row.category_source === "rule" ? "Classé d'après vos choix" : undefined}>
                          <option value="">Non classé</option>
                          {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
                        </select>
                      ) : (categories.find((category) => category.id === row.category_id)?.name ?? "Non classé")}
                    </td>
                    <td className={Number(row.amount) > 0 ? "positive" : undefined}>{money(row.amount, row.currency)}</td>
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
