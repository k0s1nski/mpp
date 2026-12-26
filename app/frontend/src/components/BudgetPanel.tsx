import { useState } from "react";
import { errorMessage, request, type Category, type CategorySummary } from "../api";
import { useCanEdit } from "../auth/currentUser";
import { money, num, parseAmount, shortDay, signedMoney } from "../format";

type Props = { summary: CategorySummary; categories: Category[]; onChanged: () => void; onError: (message: string) => void };

/** Spending of the month by category, against the month before and the user's limits (ADR 0030). */
export default function BudgetPanel({ summary, categories, onChanged, onError }: Props) {
  const canEdit = useCanEdit();
  const [editing, setEditing] = useState(false);
  const spent = (amount: string) => Math.max(0, -Number(amount));
  const lines = summary.categories.filter((line) => !line.is_transfer && (Number(line.amount) < 0 || line.limit != null))
    .sort((a, b) => spent(b.amount) - spent(a.amount));
  const largest = Math.max(1, ...lines.map((line) => Math.max(spent(line.amount), num(line.limit) ?? 0)));
  const previous = summary.previous;
  const more = previous ? Number(previous.spending) - Number(summary.spending) : 0;

  return (
    <>
      <p className="cash-summary">Revenus <strong className="positive">{money(summary.income)}</strong> · Dépenses <strong>{money(summary.spending)}</strong> <small>(hors virements internes et épargne)</small></p>
      {previous && Number(previous.spending) !== 0 && (
        <p className="cash-summary">
          {more === 0 ? "Autant dépensé" : `${money(Math.abs(more))} de ${more > 0 ? "plus" : "moins"} dépensés`} que du {shortDay(previous.start)} au {shortDay(previous.end)}.
        </p>
      )}
      {lines.length > 0 && (
        <ul className="category-summary budget-lines" aria-label="Dépenses par catégorie">
          {lines.map((line) => {
            const amount = spent(line.amount);
            const limit = num(line.limit);
            const over = limit !== null && amount > limit;
            const change = previous ? amount - spent(line.previous_amount) : 0;
            return (
              <li key={line.category_id ?? "none"}>
                <span>{line.name ?? "Non classé"}{over && <> <span className="status-pill failed">Dépassé</span></>}</span>
                <span className={`category-bar ${over ? "over" : ""}`} aria-hidden="true">
                  <span style={{ width: `${(amount / largest) * 100}%` }} />
                  {limit !== null && <i style={{ left: `calc(${(limit / largest) * 100}% - 2px)` }} />}
                </span>
                <span className="budget-amount">
                  <strong>{money(amount)}</strong>{limit !== null && <> sur {money(limit)}</>}
                  {previous && change !== 0 && <small className="cell-sub">{signedMoney(change)} en un mois</small>}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {canEdit && (
        <button type="button" className="button button-quiet button-small" aria-expanded={editing} onClick={() => setEditing(!editing)}>
          {editing ? "Fermer les plafonds" : "Fixer des plafonds"}
        </button>
      )}
      {editing && (
        <div className="limit-editor" role="group" aria-label="Plafonds par mois">
          <p className="muted-line">Le plus que vous voulez dépenser chaque mois, tous comptes confondus. Laissez vide pour ne pas fixer de plafond.</p>
          {categories.filter((category) => !category.is_transfer && category.seed_key !== "income").map((category) => (
            <LimitField key={category.id} category={category} value={category.limit} onChanged={onChanged} onError={onError} />
          ))}
        </div>
      )}
    </>
  );
}

function LimitField({ category, value, onChanged, onError }: { category: Category; value: string | null | undefined; onChanged: () => void; onError: (message: string) => void }) {
  const shown = value == null ? "" : String(Number(value)).replace(".", ",");
  const [text, setText] = useState(shown);

  async function save() {
    if (text.trim() === shown) return;
    const amount = text.trim() === "" ? null : parseAmount(text);
    if (text.trim() !== "" && (amount === null || Number(amount) <= 0)) {
      onError("Saisissez un plafond supérieur à zéro, par exemple 250.");
      return;
    }
    onError("");
    try {
      await request(`/api/categories/${category.id}/limit`, { method: "PUT", body: JSON.stringify({ amount }) });
      onChanged();
    } catch (failure) {
      onError(errorMessage(failure, "Le plafond n'a pas pu être enregistré."));
    }
  }

  return (
    <label>{category.name}
      <input inputMode="decimal" placeholder="€ par mois" value={text} onChange={(event) => setText(event.target.value)}
        onBlur={() => void save()} onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); }} />
    </label>
  );
}
