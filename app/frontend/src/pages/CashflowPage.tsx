import { useEffect, useState } from "react";
import { cashKindLabels, CASH_ACCOUNT_KINDS, errorMessage, request, type Account, type CashMovement } from "../api";
import { money } from "../format";

export default function CashflowPage() {
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountId, setAccountId] = useState("");
  const [rows, setRows] = useState<CashMovement[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    request<Account[]>("/api/accounts")
      .then((data) => setAccounts(data.filter((account) => CASH_ACCOUNT_KINDS.includes(account.kind))))
      .catch((failure) => setError(errorMessage(failure, "Les comptes n'ont pas pu être chargés.")));
  }, []);

  useEffect(() => {
    setRows(null);
    const query = accountId ? `?account_id=${accountId}` : "";
    request<CashMovement[]>(`/api/cash-movements${query}`)
      .then(setRows)
      .catch((failure) => { setRows([]); setError(errorMessage(failure, "Les mouvements n'ont pas pu être chargés.")); });
  }, [accountId]);

  const name = (id: number) => accounts.find((account) => account.id === id)?.name ?? "—";
  const incoming = (rows ?? []).filter((row) => Number(row.amount) > 0).reduce((sum, row) => sum + Number(row.amount), 0);
  const outgoing = (rows ?? []).filter((row) => Number(row.amount) < 0).reduce((sum, row) => sum + Number(row.amount), 0);

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Mouvements</h1>
          <p className="subtitle">Carte, virements et prélèvements de vos banques reliées.</p>
        </div>
      </section>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      <section className="panel holdings-panel" aria-labelledby="cash-title">
        <div className="panel-heading holdings-heading">
          <h2 id="cash-title">Derniers mouvements</h2>
          <div className="inline-filter">
            <label htmlFor="cash-account">Compte</label>
            <select id="cash-account" value={accountId} onChange={(event) => setAccountId(event.target.value)}>
              <option value="">Tous les comptes</option>
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
            </select>
          </div>
        </div>
        {rows !== null && rows.length > 0 && (
          <p className="cash-summary">Entrées <strong className="positive">{money(incoming)}</strong> · Sorties <strong>{money(outgoing)}</strong></p>
        )}
        {rows === null ? <div className="table-state">Chargement…</div> : rows.length === 0 ? (
          <div className="empty-state"><p>Aucun mouvement. Reliez une banque depuis la page Comptes.</p></div>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Mouvements (défilement)">
            <table>
              <thead>
                <tr><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Libellé</th><th scope="col">Type</th><th scope="col">Montant</th></tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{row.booking_date}</td>
                    <td>{name(row.account_id)}</td>
                    <td className="cash-label">{row.label}{row.counterparty && <small className="cell-sub">{row.counterparty}</small>}</td>
                    <td>{cashKindLabels[row.kind]}</td>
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
