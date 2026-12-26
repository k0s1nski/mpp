import { useEffect, useState, type FormEvent } from "react";
import { errorMessage, request, type Allocation } from "../api";
import CardTable from "./CardTable";
import { settingsHref } from "./SettingsNav";
import { money, num, signedMoney, weight } from "../format";
import { routeHref } from "../router";

/** "1 500" or "1500,50" typed by the owner, sent as "1500.50". */
function parseAmount(text: string): string | null {
  const cleaned = text.replace(/[\s\u202f€]/g, "").replace(",", ".");
  return /^\d+(\.\d{1,2})?$/.test(cleaned) ? cleaned : null;
}

/**
 * Allocation cible (ADR 0027): each group's share of net worth against its target,
 * how much to move to get back on target, and how to split a new contribution.
 */
export default function AllocationPanel({ version }: { version: number }) {
  const [allocation, setAllocation] = useState<Allocation | null>(null);
  const [contribution, setContribution] = useState("");
  const [applied, setApplied] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    // Rebuilt from a number: only digits and a dot reach the URL.
    const amount = Number(applied);
    const query = applied && Number.isFinite(amount) && amount > 0 ? `?contribution=${amount.toFixed(2)}` : "";
    request<Allocation>(`/api/portfolio/allocation${query}`).then(setAllocation)
      .catch((failure) => setError(errorMessage(failure, "L'allocation n'a pas pu être chargée.")));
  }, [version, applied]);

  function simulate(event: FormEvent) {
    event.preventDefault();
    const amount = contribution.trim() === "" ? "" : parseAmount(contribution);
    if (amount === null) {
      setError("Saisissez un montant, par exemple 500 ou 500,50.");
      return;
    }
    setError("");
    setApplied(amount);
  }

  if (!allocation || allocation.groups.length === 0) return null;
  const hasTargets = allocation.groups.some((group) => group.target_pct != null);

  return (
    <section className="panel allocation-panel" aria-labelledby="allocation-title">
      <div className="panel-heading">
        <div>
          <h2 id="allocation-title">Allocation cible</h2>
          <p className="panel-note">
            {hasTargets ? `Cibles définies : ${weight(allocation.target_sum_pct, 0)} du patrimoine.` : "Aucune cible définie."}{" "}
            <a href={settingsHref("donnees")}>Régler les cibles dans Réglages › Regroupements</a>
          </p>
        </div>
        {hasTargets && (
          <form className="inline-filter" onSubmit={simulate}>
            <label htmlFor="allocation-contribution">Nouvel apport</label>
            <input id="allocation-contribution" className="rate-input" inputMode="decimal" placeholder="ex. 500" value={contribution} onChange={(event) => setContribution(event.target.value)} />
            <button type="submit" className="button button-quiet button-small">Répartir</button>
          </form>
        )}
      </div>
      {error && <div className="alert" role="alert"><span>{error}</span><button type="button" onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}
      {allocation.incomplete && <p className="muted-line"><span className="status-pill warn">Incomplet</span> Un montant manque dans un regroupement : les écarts sont approximatifs.</p>}
      <div className="table-scroll flat scroll-x" tabIndex={0} role="region" aria-label="Répartition par regroupement">
        <CardTable className="users-table">
          <thead>
            <tr><th scope="col">Regroupement</th><th scope="col">Montant</th><th scope="col">Actuel</th><th scope="col">Cible</th><th scope="col">Écart</th><th scope="col">Pour revenir à la cible</th>{num(allocation.contribution) ? <th scope="col">Apport de {money(allocation.contribution)}</th> : null}</tr>
          </thead>
          <tbody>
            {allocation.groups.map((group) => (
              <tr key={group.group_id}>
                <td>{group.name}</td>
                <td>{money(group.amount)}</td>
                <td>
                  <span className="target-bar" aria-hidden="true">
                    <span className="target-fill" style={{ width: `${Math.min(100, num(group.current_pct) ?? 0)}%` }} />
                    {group.target_pct != null && <span className="target-mark" style={{ left: `${Math.min(100, num(group.target_pct) ?? 0)}%` }} />}
                  </span>
                  {weight(group.current_pct)}
                </td>
                <td>{group.target_pct == null ? "—" : weight(group.target_pct, 0)}</td>
                <td className={Math.abs(num(group.gap_pct) ?? 0) >= 5 ? "negative" : undefined}>{group.gap_pct == null ? "—" : `${(num(group.gap_pct) ?? 0) > 0 ? "+" : ""}${weight(group.gap_pct)}`}</td>
                <td>{group.rebalance == null ? "—" : num(group.rebalance) === 0 ? "À l'équilibre" : `${(num(group.rebalance) ?? 0) > 0 ? "Ajouter" : "Alléger"} ${money(Math.abs(num(group.rebalance) ?? 0))}`}</td>
                {num(allocation.contribution) ? <td>{num(group.contribution) ? signedMoney(group.contribution) : "—"}</td> : null}
              </tr>
            ))}
          </tbody>
        </CardTable>
      </div>
      {num(allocation.unallocated) ? <p className="muted-line">Reste non réparti : {money(allocation.unallocated)} (tous les regroupements ciblés sont déjà à leur cible ou au-dessus).</p> : null}
    </section>
  );
}
