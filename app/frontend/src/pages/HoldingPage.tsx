import { useEffect, useState } from "react";
import type { AppState } from "../App";
import { errorMessage, request, transactionLabels, type Transaction } from "../api";
import { money, quantity, signedMoney, trendClass } from "../format";
import { routeHref } from "../router";
import { priceNote } from "./PortfolioPage";

type Props = AppState & { instrumentId: number };

export default function HoldingPage({ portfolio, accounts, instruments, version, instrumentId, openDialog, setError }: Props) {
  const instrument = instruments.find((item) => item.id === instrumentId);
  const positions = (portfolio?.positions ?? []).filter((item) => item.instrument_id === instrumentId);
  const [transactions, setTransactions] = useState<Transaction[]>([]);

  useEffect(() => {
    request<Transaction[]>(`/api/transactions?instrument_id=${instrumentId}`)
      .then((rows) => setTransactions(rows.filter((row) => row.instrument_id === instrumentId)))
      .catch((failure) => setError(errorMessage(failure, "Les opérations n'ont pas pu être chargées.")));
  }, [instrumentId, version, setError]);

  if (!instrument) {
    return (
      <section className="empty-state">
        <h1>Valeur inconnue</h1>
        <p><a href={routeHref({ page: "portfolio" })}>Retour au portefeuille</a></p>
      </section>
    );
  }

  const accountName = (id: number) => accounts.find((item) => item.id === id)?.name ?? "";
  return (
    <>
      <nav className="breadcrumb" aria-label="Fil d'Ariane"><a href={routeHref({ page: "portfolio" })}>Portefeuille</a> / {instrument.symbol}</nav>
      <section className="page-heading">
        <div>
          <h1>{instrument.name}</h1>
          <p className="subtitle">{instrument.symbol}{instrument.sector ? ` · ${instrument.sector}` : ""}</p>
        </div>
        <button className="button button-primary" onClick={() => openDialog({ mode: "create", instrumentId })}>Ajouter une opération</button>
      </section>

      <section className="account-grid" aria-label="Positions par compte">
        {positions.map((position) => (
          <article className="panel account-card" key={position.account_id} aria-label={accountName(position.account_id)}>
            <h3>{accountName(position.account_id)}</h3>
            <strong className="account-value">{money(position.value)}</strong>
            <small>{priceNote(position)}</small>
            <dl>
              <div><dt>Quantité</dt><dd>{quantity(position.quantity)}</dd></div>
              <div><dt>PMP</dt><dd>{money(position.pmp)}</dd></div>
              <div><dt>Plus-value</dt><dd className={trendClass(position.unrealised)}>{signedMoney(position.unrealised)}</dd></div>
              <div><dt>Impôt estimé si vendu</dt><dd>{money(position.tax_if_sold)}</dd></div>
              <div><dt>Net si vendu</dt><dd>{money(position.net_if_sold)}</dd></div>
              {position.next_unlock && <div><dt>Bloqué</dt><dd>{quantity(position.locked_quantity)} parts jusqu'au {position.next_unlock}</dd></div>}
            </dl>
            {position.tax_note && <small>{position.tax_note}</small>}
          </article>
        ))}
      </section>

      <section className="panel holdings-panel" aria-labelledby="holding-transactions">
        <div className="panel-heading"><h2 id="holding-transactions">Opérations</h2></div>
        {transactions.length === 0 ? <p className="muted-line">Aucune opération sur cette valeur.</p> : (
          <div className="table-scroll">
            <table>
              <thead><tr><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Type</th><th scope="col">Quantité</th><th scope="col">Prix</th><th scope="col">Montant</th></tr></thead>
              <tbody>
                {transactions.map((tx) => (
                  <tr key={tx.id}>
                    <td>{tx.date}</td><td>{accountName(tx.account_id)}</td><td>{transactionLabels[tx.kind]}</td>
                    <td>{tx.quantity ? quantity(tx.quantity) : "—"}</td><td>{tx.unit_price ? money(tx.unit_price) : "—"}</td><td>{tx.amount ? money(tx.amount) : "—"}</td>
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
