import { useEffect, useState } from "react";
import type { AppState } from "../App";
import { errorMessage, request, transactionLabels, type Instrument, type JobRun, type Transaction } from "../api";
import CardTable from "../components/CardTable";
import NavDialog from "../components/NavDialog";
import { dateTime, money, quantity, shortDay, tradeAmount } from "../format";
import { useBackgroundTask } from "../hooks/useBackgroundTask";
import { useCanEdit } from "../auth/currentUser";
import { askedAccount } from "../router";

const stageLabels: Record<string, string> = {
  banks: "Banques", prices: "Cours", benchmark: "CAC 40", news: "Actualités", signals: "Signaux", explanations: "Explications",
};

export default function TransactionsPage({ accounts, instruments, version, reload, openDialog, setError }: AppState) {
  const canEdit = useCanEdit();
  const [transactions, setTransactions] = useState<Transaction[] | null>(null);
  const [accountFilter, setAccountFilter] = useState(askedAccount);
  const [runs, setRuns] = useState<JobRun[]>([]);
  const [navFund, setNavFund] = useState<Instrument | null>(null);

  const loadRuns = () => request<JobRun[]>("/api/collection/runs?limit=10").then(setRuns).catch(() => setRuns([]));
  const refresh = useBackgroundTask({
    startPath: "/api/collection/run",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: () => "Données actualisées.",
    onFinished: async () => { await Promise.all([reload(), loadRuns()]); },
  });

  useEffect(() => {
    const query = accountFilter ? `?account_id=${accountFilter}` : "";
    request<Transaction[]>(`/api/transactions${query}`)
      .then(setTransactions)
      .catch((failure) => setError(errorMessage(failure, "Les opérations n'ont pas pu être chargées.")));
  }, [accountFilter, version, setError]);

  useEffect(() => { void loadRuns(); }, []);

  const accountName = (id: number) => accounts.find((item) => item.id === id)?.name ?? "—";
  const instrument = (id: number | null) => instruments.find((item) => item.id === id);
  const funds = instruments.filter((item) => item.kind === "fund");

  async function remove(tx: Transaction) {
    if (!window.confirm(`Supprimer l'opération du ${shortDay(tx.date)} ?`)) return;
    try {
      await request(`/api/transactions/${tx.id}`, { method: "DELETE" });
      await reload();
    } catch (failure) {
      setError(errorMessage(failure, "L'opération n'a pas pu être supprimée."));
    }
  }

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Opérations</h1>
          <p className="subtitle">Achats, ventes, dividendes et frais, saisis ou importés.</p>
        </div>
        {canEdit && <button type="button" className="button button-primary" onClick={() => openDialog({ mode: "create" })}>Ajouter une opération</button>}
      </section>

      <section className="panel holdings-panel" aria-labelledby="history-title">
        <div className="panel-heading holdings-heading">
          <h2 id="history-title">Historique</h2>
          <div className="inline-filter">
            <label htmlFor="history-account">Compte</label>
            <select id="history-account" value={accountFilter} onChange={(event) => setAccountFilter(event.target.value)}>
              <option value="">Tous</option>
              {accounts.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
            <a className="button button-quiet button-small" download href={`/api/transactions/export${accountFilter ? `?account_id=${encodeURIComponent(accountFilter)}` : ""}`}>Exporter</a>
          </div>
        </div>
        {transactions === null ? <div className="table-state">Chargement…</div> : transactions.length === 0 ? (
          <div className="empty-state">
            <h3>Aucune opération</h3>
            <p>Saisissez vos achats passés : la date, le prix et la quantité suffisent.</p>
          </div>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Opérations (défilement)">
            <CardTable>
              <thead>
                <tr><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Type</th><th scope="col">Valeur</th><th scope="col">Quantité</th><th scope="col">Prix</th><th scope="col">Montant</th><th scope="col"><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody>
                {transactions.map((tx) => (
                  <tr key={tx.id}>
                    <td>{shortDay(tx.date)}{tx.unlock_date && <small className="cell-sub">déblocage {shortDay(tx.unlock_date)}</small>}</td>
                    <td>{accountName(tx.account_id)}</td>
                    <td>{transactionLabels[tx.kind]}</td>
                    <td>{instrument(tx.instrument_id)?.symbol ?? "—"}</td>
                    <td>{tx.quantity ? quantity(tx.quantity) : "—"}</td>
                    <td>{tx.unit_price ? money(tx.unit_price) : "—"}</td>
                    <td>{money(tradeAmount(tx))}{tx.fees && Number(tx.fees) > 0 && <small className="cell-sub">frais {money(tx.fees)}</small>}</td>
                    <td className="row-actions">
                      {canEdit && <>
                      <button className="button button-quiet button-small" aria-label={`Modifier l'opération du ${shortDay(tx.date)}`} onClick={() => openDialog({ mode: "edit", transaction: tx })}>Modifier</button>
                      <button className="button button-quiet button-small" aria-label={`Supprimer l'opération du ${shortDay(tx.date)}`} onClick={() => void remove(tx)}>Supprimer</button>
                      </>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </CardTable>
          </div>
        )}
      </section>

      <section className="content-grid">
        <section className="panel" aria-labelledby="funds-title">
          <div className="panel-heading"><h2 id="funds-title">Fonds d'épargne salariale</h2></div>
          {funds.length === 0 ? <p className="muted-line">Aucun fonds. Ajoutez un achat sur un compte d'épargne salariale pour en créer un.</p> : (
            <ul className="fund-list">
              {funds.map((fund) => (
                <li key={fund.id}>
                  <span><strong>{fund.symbol}</strong> {fund.name}</span>
                  {canEdit && <button className="button button-quiet button-small" aria-label={`Valeur liquidative ${fund.symbol}`} onClick={() => setNavFund(fund)}>Valeur liquidative</button>}
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel" aria-labelledby="data-title">
          <div className="panel-heading">
            <h2 id="data-title">Données</h2>
            {canEdit && (
              <button className="button button-primary button-small" disabled={refresh.running} onClick={() => void refresh.start({ instrument_id: null })}>
                {refresh.running ? "Actualisation…" : "Actualiser les données"}
              </button>
            )}
          </div>
          {refresh.outcome && <div className={refresh.outcome.kind === "success" ? "notice" : "alert"} role="status">{refresh.outcome.message}</div>}
          <p className="muted-line">Collecte automatique chaque soir après la clôture de Paris.</p>
          <ul className="run-list">
            {runs.map((run) => (
              <li key={run.id} className={run.status}>
                <strong>{stageLabels[run.stage] ?? run.stage}</strong>
                <span>{run.status === "succeeded" ? "réussi" : run.status === "failed" ? "en échec" : "en cours"} · {dateTime(run.started_at)}</span>
                {run.detail.errors && Object.keys(run.detail.errors).length > 0 && <small>Sans données : {Object.keys(run.detail.errors).join(", ")}</small>}
                {run.detail.error && <small>{run.detail.error}</small>}
              </li>
            ))}
          </ul>
        </section>
      </section>

      {navFund && <NavDialog fund={navFund} onClose={() => setNavFund(null)} onSaved={reload} />}
    </>
  );
}
