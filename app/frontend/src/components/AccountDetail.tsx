import { useEffect, useState, type FormEvent } from "react";
import {
  CASH_ACCOUNT_KINDS, errorMessage, request, type Account, type AssetGroup, type CashMovement, type HistoryPoint,
} from "../api";
import { useCanEdit } from "../auth/currentUser";
import { money, parseAmount, shortDay, signedMoney, trendClass } from "../format";
import { routeHref } from "../router";
import HistoryChart from "./HistoryChart";

type Props = { account: Account; groups: AssetGroup[]; points: HistoryPoint[]; onSaved: () => Promise<void> };

const RECENT = 5;

/** One account opened in Comptes: its evolution, latest movements and what can be changed. */
export default function AccountDetail({ account, groups, points, onSaved }: Props) {
  const canEdit = useCanEdit();
  const hasMovements = CASH_ACCOUNT_KINDS.includes(account.kind) && account.balance_source === "reported";
  const [movements, setMovements] = useState<CashMovement[] | null>(null);

  useEffect(() => {
    if (!hasMovements) return;
    request<CashMovement[]>(`/api/cash-movements?account_id=${account.id}&limit=${RECENT}`).then(setMovements).catch(() => setMovements([]));
  }, [account.id, hasMovements]);

  return (
    <div className="account-detail">
      <HistoryChart points={points} label={`Évolution de ${account.name}`} height={190} />
      {hasMovements && (
        <section aria-label={`Derniers mouvements de ${account.name}`}>
          <h4>Derniers mouvements</h4>
          {movements === null ? <p className="muted-line">Chargement…</p> : movements.length === 0 ? <p className="muted-line">Aucun mouvement.</p> : (
            <ul className="account-list">
              {movements.map((row) => (
                <li key={row.id}>
                  <div>{row.label}<small className="cell-sub">{shortDay(row.booking_date)}</small></div>
                  <span className={Number(row.amount) > 0 ? trendClass(row.amount) : undefined}>{signedMoney(row.amount)}</span>
                </li>
              ))}
            </ul>
          )}
          <a href={`${routeHref({ page: "cashflow" })}?compte=${account.id}`}>Voir tous les mouvements</a>
        </section>
      )}
      {!CASH_ACCOUNT_KINDS.includes(account.kind) && <a href={`${routeHref({ page: "transactions" })}?compte=${account.id}`}>Voir les opérations</a>}
      {canEdit && <AccountForm account={account} groups={groups} onSaved={onSaved} />}
    </div>
  );
}

function AccountForm({ account, groups, onSaved }: Omit<Props, "points">) {
  const manual = account.balance_source === "manual";
  const [name, setName] = useState(account.name);
  const [group, setGroup] = useState(String(account.asset_group_id ?? ""));
  const [balance, setBalance] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const amount = balance.trim() ? parseAmount(balance) : undefined;
    if (amount === null) {
      setMessage({ ok: false, text: "Saisissez un montant, par exemple 1500 ou 1500,50." });
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      await request(`/api/accounts/${account.id}`, { method: "PATCH", body: JSON.stringify({
        ...(name.trim() !== account.name ? { name: name.trim() } : {}),
        ...(group && Number(group) !== account.asset_group_id ? { asset_group_id: Number(group) } : {}),
        ...(amount !== undefined ? { manual_balance: amount } : {}),
      }) });
      await onSaved();
      setBalance("");
      setMessage({ ok: true, text: "Compte enregistré." });
    } catch (failure) {
      setMessage({ ok: false, text: errorMessage(failure, "Le compte n'a pas pu être enregistré.") });
    } finally {
      setSaving(false);
    }
  }

  const changed = name.trim() !== account.name || group !== String(account.asset_group_id ?? "") || balance.trim() !== "";
  return (
    <form className="account-form" aria-label={`Modifier ${account.name}`} onSubmit={(event) => void submit(event)}>
      <label>Nom<input required maxLength={80} value={name} onChange={(event) => setName(event.target.value)} /></label>
      <label>Regroupement
        <select value={group} onChange={(event) => setGroup(event.target.value)}>
          {!account.asset_group_id && <option value="">À choisir</option>}
          {groups.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      {manual && (
        <label>Nouveau solde (€)
          <input inputMode="decimal" placeholder={money(account.manual_balance)} value={balance} onChange={(event) => setBalance(event.target.value)} />
        </label>
      )}
      <button type="submit" className="button button-primary button-small" disabled={saving || !changed || !name.trim()}>{saving ? "Enregistrement…" : "Enregistrer"}</button>
      {message && <p className={message.ok ? "job-feedback success" : "job-feedback error"} role={message.ok ? "status" : "alert"}>{message.text}</p>}
    </form>
  );
}
