import { useCallback, useEffect, useRef, useState } from "react";
import { cashKindLabels, CASH_ACCOUNT_KINDS, errorMessage, request, type Account, type CashMovement, type Category, type CategorySummary, type MonthFlow, type RecurringPayment } from "../api";
import CardTable from "../components/CardTable";
import { useCanEdit } from "../auth/currentUser";
import BudgetPanel from "../components/BudgetPanel";
import MonthBars from "../components/MonthBars";
import RecurringPanel from "../components/RecurringPanel";
import { money, shortDay, today } from "../format";
import { lastDay, monthLabel, shiftMonth } from "../months";
import { askedAccount } from "../router";

/** Movements asked for at a time; « Afficher la suite » loads the next ones. */
const PAGE_SIZE = 200;
const MAX_PAGE = 1000;

export default function CashflowPage() {
  const canEdit = useCanEdit();
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [accountId, setAccountId] = useState(askedAccount);
  const [month, setMonth] = useState(() => today().slice(0, 7));
  const [rows, setRows] = useState<CashMovement[] | null>(null);
  const [summary, setSummary] = useState<CategorySummary | null>(null);
  const [trend, setTrend] = useState<MonthFlow[]>([]);
  const [recurring, setRecurring] = useState<RecurringPayment[] | null>(null);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const [uncategorised, setUncategorised] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  // Only the latest list asked for is shown, whatever order the answers come in.
  const asked = useRef(0);

  const loadCategories = useCallback(() => request<Category[]>("/api/categories").then(setCategories).catch(() => setCategories([])), []);
  useEffect(() => {
    request<Account[]>("/api/accounts")
      .then((data) => setAccounts(data.filter((account) => CASH_ACCOUNT_KINDS.includes(account.kind))))
      .catch((failure) => setError(errorMessage(failure, "Les comptes n'ont pas pu être chargés.")));
    request<RecurringPayment[]>("/api/cash-movements/recurring").then(setRecurring).catch(() => setRecurring(null));
    void loadCategories();
  }, [loadCategories]);

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(text.trim().length < 2 ? "" : text.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [text]);

  const chosen = accountId ? `account_id=${encodeURIComponent(accountId)}` : "";
  const account = chosen && `&${chosen}`;
  const loadRows = useCallback(async (offset: number, limit: number) => {
    const turn = ++asked.current;
    try {
      const page = query
        ? await request<CashMovement[]>("/api/cash-movements/search", {
          method: "POST", body: JSON.stringify({ text: query, account_id: accountId ? Number(accountId) : null, uncategorised, limit, offset }),
        })
        : await request<CashMovement[]>(`/api/cash-movements?date_from=${month}-01&date_to=${lastDay(month)}${account}${uncategorised ? "&uncategorised=true" : ""}&limit=${limit}&offset=${offset}`);
      if (turn !== asked.current) return;
      setRows((current) => (offset === 0 ? page : [...(current ?? []), ...page]));
      setHasMore(page.length === limit);
    } catch (failure) {
      if (turn !== asked.current) return;
      setRows((current) => current ?? []);
      setError(errorMessage(failure, "Les mouvements n'ont pas pu être chargés."));
    }
  }, [account, accountId, month, query, uncategorised]);
  const loadSummary = useCallback(() => {
    request<CategorySummary>(`/api/cash-movements/summary?month=${month}${account}`).then(setSummary).catch(() => setSummary(null));
  }, [account, month]);

  useEffect(() => {
    setRows(null);
    void loadRows(0, PAGE_SIZE);
  }, [loadRows]);
  useEffect(() => { loadSummary(); }, [loadSummary]);
  // The last twelve months stay in view while an earlier one is chosen among them.
  const trendEnd = month > shiftMonth(today().slice(0, 7), -12) ? today().slice(0, 7) : month;
  useEffect(() => {
    request<MonthFlow[]>(`/api/cash-movements/trend?month=${trendEnd}${account}`).then(setTrend).catch(() => setTrend([]));
  }, [account, trendEnd]);

  async function choose(row: CashMovement, value: string) {
    setError("");
    try {
      const result = await request<{ similar_updated: number }>(`/api/cash-movements/${row.id}`, {
        method: "PATCH", body: JSON.stringify({ category_id: value ? Number(value) : null, apply_to_similar: true }),
      });
      setNotice(result.similar_updated > 0
        ? `Classé, ainsi que ${result.similar_updated} mouvement${result.similar_updated > 1 ? "s" : ""} du même tiers. Les prochains le seront aussi.`
        : "Classé. Les prochains mouvements de ce tiers le seront aussi.");
      void loadRows(0, Math.min(MAX_PAGE, Math.max(PAGE_SIZE, rows?.length ?? 0)));
      loadSummary();
    } catch (failure) {
      setError(errorMessage(failure, "La catégorie n'a pas pu être enregistrée."));
    }
  }

  const name = (id: number) => accounts.find((account) => account.id === id)?.name ?? "—";
  const hasFlows = trend.some((item) => Number(item.income) !== 0 || Number(item.spending) !== 0);

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Budget</h1>
          <p className="subtitle">Carte, virements et prélèvements de vos banques reliées, classés automatiquement.</p>
        </div>
      </section>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {notice && <div className="notice" role="status"><span>{notice}</span><button type="button" className="text-button" onClick={() => setNotice("")} aria-label="Fermer le message">×</button></div>}

      <section className="panel" aria-labelledby="budget-title">
        <div className="panel-heading">
          <h2 id="budget-title">Budget de {monthLabel(month)}</h2>
          <div className="inline-filter">
            <button type="button" className="icon-button step" onClick={() => setMonth((current) => shiftMonth(current, -1))} aria-label="Mois précédent">‹</button>
            <button type="button" className="icon-button step" onClick={() => setMonth((current) => shiftMonth(current, 1))} disabled={month >= today().slice(0, 7)} aria-label="Mois suivant">›</button>
            <label htmlFor="cash-account">Compte</label>
            <select id="cash-account" value={accountId} onChange={(event) => setAccountId(event.target.value)}>
              <option value="">Tous les comptes</option>
              {accounts.map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
            </select>
          </div>
        </div>
        {summary && <BudgetPanel summary={summary} categories={categories} onError={setError} onChanged={() => { void loadCategories(); loadSummary(); }} />}
      </section>

      {hasFlows && (
        <section className="panel" aria-labelledby="trend-title">
          <div className="panel-heading"><h2 id="trend-title">Sur 12 mois</h2><span className="panel-note">Choisissez un mois pour l'ouvrir</span></div>
          <MonthBars label="Revenus et dépenses par mois" months={trend} current={month} onSelect={setMonth} />
        </section>
      )}

      {recurring && <RecurringPanel payments={recurring} accountName={name} />}

      <section className="panel holdings-panel" aria-labelledby="cash-title">
        <div className="panel-heading holdings-heading">
          <h2 id="cash-title">{query ? `Recherche « ${query} »` : `Mouvements de ${monthLabel(month)}`}</h2>
          <div className="panel-actions">
            <a className="button button-quiet button-small" download href={`/api/cash-movements/export?date_from=${month}-01&date_to=${lastDay(month)}${account}`}>Exporter le mois</a>
            <a className="button button-quiet button-small" download href={`/api/cash-movements/export${chosen && `?${chosen}`}`}>Tout exporter</a>
          </div>
        </div>
        <div className="movement-filters">
          <input type="search" aria-label="Rechercher un mouvement" placeholder="Libellé, tiers ou montant, tous les mois" maxLength={80} value={text} onChange={(event) => setText(event.target.value)} />
          <label className="check-label"><input type="checkbox" checked={uncategorised} onChange={(event) => setUncategorised(event.target.checked)} /> Non classés seulement</label>
        </div>
        {rows === null ? <div className="table-state">Chargement…</div> : rows.length === 0 ? (
          <div className="empty-state"><p>{query ? "Aucun mouvement ne correspond." : uncategorised ? "Tous les mouvements du mois sont classés." : "Aucun mouvement ce mois-ci. Reliez une banque depuis la page Comptes."}</p></div>
        ) : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Mouvements (défilement)">
            <CardTable className="movements-table">
              <thead>
                <tr><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Libellé</th><th scope="col">Type</th><th scope="col">Catégorie</th><th scope="col">Montant</th></tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{shortDay(row.booking_date)}</td>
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
            </CardTable>
          </div>
        )}
        {hasMore && rows !== null && rows.length > 0 && (
          <p className="more-rows"><button type="button" className="button button-quiet" onClick={() => void loadRows(rows.length, PAGE_SIZE)}>Afficher la suite</button></p>
        )}
      </section>
    </>
  );
}
