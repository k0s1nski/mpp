import type { RecurringPayment } from "../api";
import { money, shortDay } from "../format";

const CADENCES: Record<RecurringPayment["cadence"], string> = { monthly: "par mois", quarterly: "par trimestre", yearly: "par an" };

/** Regular payments found in the movements (ADR 0030). */
export default function RecurringPanel({ payments, accountName }: { payments: RecurringPayment[]; accountName: (id: number) => string }) {
  const yearly = payments.reduce((sum, payment) => sum + Number(payment.yearly), 0);
  return (
    <section className="panel" aria-labelledby="recurring-title">
      <div className="panel-heading">
        <h2 id="recurring-title">Paiements récurrents</h2>
        {payments.length > 0 && <span className="panel-note">Environ {money(yearly / 12)} par mois, {money(yearly)} par an</span>}
      </div>
      {payments.length === 0 ? (
        <p className="muted-line">Aucun abonnement repéré. Il faut trois paiements réguliers d'un montant proche, ou deux à un an d'écart.</p>
      ) : (
        <ul className="account-list">
          {payments.map((payment, index) => (
            <li key={index}>
              <div>
                <strong>{payment.name}</strong>
                <small className="cell-sub">{accountName(payment.account_id)} · prochain vers le {shortDay(payment.next_date)}</small>
              </div>
              <div className="account-amount">
                <strong>{money(payment.amount)}</strong> {CADENCES[payment.cadence]}
                {payment.previous_amount && <small className="cell-sub">{money(payment.previous_amount)} la fois d'avant</small>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
