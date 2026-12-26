import { useEffect, useState, type FormEvent } from "react";
import type { AppState } from "../App";
import { describeRegeneration, errorMessage, eventLabels, request, transactionLabels, type HoldingDetail, type HoldingRule, type NewsArticle, type Transaction } from "../api";
import CardTable from "../components/CardTable";
import ArticleList from "../components/ArticleList";
import LineChart from "../components/LineChart";
import PeriodPicker, { type Period } from "../components/PeriodPicker";
import SignalCard from "../components/SignalCard";
import { daysBetween, frenchDates, money, num, quantity, ratio, shortDay, signedMoney, tradeAmount, trendClass } from "../format";
import { useBackgroundTask } from "../hooks/useBackgroundTask";
import { routeHref } from "../router";
import { priceNote } from "./PortfolioPage";
import { useCanEdit } from "../auth/currentUser";

type Props = AppState & { instrumentId: number };
type RuleForm = Record<"target_weight_pct" | "buy_below" | "sell_above" | "stop" | "note", string>;

function toForm(rule: HoldingRule | null): RuleForm {
  const text = (value: number | string | null | undefined) => (value === null || value === undefined ? "" : String(value));
  return { target_weight_pct: text(rule?.target_weight_pct), buy_below: text(rule?.buy_below), sell_above: text(rule?.sell_above), stop: text(rule?.stop), note: text(rule?.note) };
}

/** Average cost per share over every account; null for a fund, whose chart shows another instrument's price. */
function averageCost(detail: HoldingDetail): number | null {
  if (detail.instrument.kind !== "share") return null;
  const lots = detail.positions.map((position) => ({ quantity: num(position.quantity) ?? 0, pmp: num(position.pmp) }));
  const held = lots.reduce((sum, lot) => sum + lot.quantity, 0);
  if (held <= 0 || lots.some((lot) => lot.pmp === null)) return null;
  return lots.reduce((sum, lot) => sum + lot.quantity * lot.pmp!, 0) / held;
}

export default function HoldingPage({ accounts, version, instrumentId, openDialog, reload, setError }: Props) {
  const canEdit = useCanEdit();
  const [detail, setDetail] = useState<HoldingDetail | null | "missing">(null);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [period, setPeriod] = useState<Period>("365");
  const [news, setNews] = useState<NewsArticle[]>([]);
  const regenerate = useBackgroundTask({
    startPath: "/api/collection/explanations",
    pollPath: (id) => `/api/collection/run/${encodeURIComponent(id)}`,
    describeSuccess: (task) => describeRegeneration(task, "holding"),
    onFinished: reload,
  });

  useEffect(() => {
    setDetail(null);
    request<HoldingDetail>(`/api/holdings/${instrumentId}`)
      .then(setDetail)
      .catch(() => setDetail("missing"));
    request<NewsArticle[]>(`/api/news?instrument_id=${instrumentId}`).then(setNews).catch(() => setNews([]));
    request<Transaction[]>(`/api/transactions?instrument_id=${instrumentId}`)
      .then((rows) => setTransactions(rows.filter((row) => row.instrument_id === instrumentId)))
      .catch((failure) => setError(errorMessage(failure, "Les opérations n'ont pas pu être chargées.")));
  }, [instrumentId, version, setError]);

  if (detail === "missing") {
    return (
      <section className="empty-state">
        <h1>Valeur inconnue</h1>
        <p><a href={routeHref({ page: "portfolio" })}>Retour aux placements</a></p>
      </section>
    );
  }
  if (detail === null) return <p className="table-state">Chargement…</p>;

  const { instrument, rule } = detail;
  const accountName = (id: number) => accounts.find((item) => item.id === id)?.name ?? "";
  const levels = [
    rule?.buy_below ? { label: "Seuil d'achat", value: rule.buy_below } : null,
    rule?.sell_above ? { label: "Objectif de vente", value: rule.sell_above } : null,
    rule?.stop ? { label: "Stop", value: rule.stop } : null,
  ].filter((level): level is { label: string; value: number } => level !== null);

  const lastPrice = detail.prices[detail.prices.length - 1];
  const prices = period === "all" ? detail.prices : detail.prices.filter((point) => daysBetween(point.date, lastPrice.date) <= Number(period));
  const cost = averageCost(detail);
  // A level far from the prices shown would flatten the curve: it is written under the chart instead.
  const closes = prices.map((point) => point.close);
  const low = Math.min(...closes);
  const high = Math.max(...closes);
  const margin = Math.max(high - low, high * 0.1);
  const lines = [...(cost === null ? [] : [{ label: "Prix de revient", value: cost }]), ...levels];
  const inView = lines.filter((line) => line.value >= low - margin && line.value <= high + margin);
  const outOfView = lines.filter((line) => !inView.includes(line));
  const trades = transactions
    .filter((tx) => (tx.kind === "buy" || tx.kind === "sell") && prices.length > 0 && tx.date >= prices[0].date)
    .map((tx) => ({
      date: tx.date,
      direction: tx.kind === "buy" ? "up" as const : "down" as const,
      label: `${transactionLabels[tx.kind]} du ${shortDay(tx.date)}${tx.quantity ? ` : ${quantity(tx.quantity)}` : ""}${tx.unit_price ? ` à ${money(tx.unit_price)}` : ""}`,
    }));

  return (
    <>
      <nav className="breadcrumb" aria-label="Fil d'Ariane"><a href={routeHref({ page: "portfolio" })}>Placements</a> / {instrument.symbol}</nav>
      <section className="page-heading">
        <div>
          <h1>{instrument.name}</h1>
          <p className="subtitle">{instrument.symbol}{instrument.sector ? ` · ${instrument.sector}` : ""}</p>
        </div>
        {canEdit && <button className="button button-primary" onClick={() => openDialog({ mode: "create", instrumentId })}>Ajouter une opération</button>}
      </section>

      <section className="content-grid">
        <section className="panel price-panel" aria-labelledby="price-title">
          <div className="panel-heading">
            <h2 id="price-title">Cours</h2>
            <PeriodPicker value={period} onChange={setPeriod} />
          </div>
          {instrument.kind === "fund" && <p className="muted-line">Cours suivi : {detail.price_symbol}</p>}
          {prices.length < 2 ? <div className="chart-empty">Pas encore assez de cours sur cette période.</div> : (
            <>
            <LineChart
              label={`Cours de ${detail.price_symbol}`}
              points={prices.map((point) => ({ date: point.date, value: point.close }))}
              overlays={[
                { label: "Moyenne 50 jours", points: prices.map((point) => ({ date: point.date, value: point.sma50 })) },
                { label: "Moyenne 200 jours", points: prices.map((point) => ({ date: point.date, value: point.sma200 })) },
              ]}
              levels={inView}
              markers={trades}
              formatValue={(value) => money(value)}
            />
            <p className="legend chart-legend">
              <i className="legend-line" /> Cours <i className="legend-ma50" /> Moyenne 50 j <i className="legend-ma200" /> Moyenne 200 j
              {trades.some((trade) => trade.direction === "up") && <span><b className="trade-up" aria-hidden="true">▲</b> Achat</span>}
              {trades.some((trade) => trade.direction === "down") && <span><b className="trade-down" aria-hidden="true">▼</b> Vente</span>}
            </p>
            {outOfView.length > 0 && <p className="muted-line">Hors du graphique : {outOfView.map((line) => `${line.label} ${money(line.value)}`).join(", ")}.</p>}
            </>
          )}
          {detail.fundamentals_latest && (
            <dl className="returns">
              <div><dt>PER</dt><dd>{detail.fundamentals_latest.pe?.toLocaleString("fr-FR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) ?? "—"}</dd></div>
              <div><dt>Rendement</dt><dd>{ratio(detail.fundamentals_latest.dividend_yield).replace("+", "")}</dd></div>
              <div><dt>Plus haut 1 an</dt><dd>{money(detail.fundamentals_latest.high_52w)}</dd></div>
            </dl>
          )}
        </section>
        <div className="stack">
          <SignalCard signal={detail.signal} />
          <section className="panel ai-text" aria-labelledby="explanation-title">
            <div className="panel-heading">
              <h2 id="explanation-title">Explication</h2>
              <div className="panel-actions">
                <span className="status-pill">Texte généré par IA</span>
                {canEdit && (
                  <button className="button button-quiet button-small" disabled={regenerate.running}
                    onClick={() => void regenerate.start({ instrument_id: instrumentId })}>
                    {regenerate.running ? "Rédaction…" : detail.explanation ? "Régénérer" : "Rédiger maintenant"}
                  </button>
                )}
              </div>
            </div>
            {regenerate.running && <p className="job-feedback working" role="status">Le modèle rédige l'explication à partir des chiffres du jour…</p>}
            {!regenerate.running && regenerate.outcome && (
              <p className={`job-feedback ${regenerate.outcome.kind}`} role="status">{regenerate.outcome.message}</p>
            )}
            {detail.explanation ? (
              <>
                <p>{frenchDates(detail.explanation.text)}</p>
                <small className="muted-line">Le {shortDay(detail.explanation.date)}, d'après les chiffres et les actualités ci-dessous ({detail.explanation.model}).</small>
              </>
            ) : <p className="muted-line">Pas encore d'explication : elle est rédigée lors de la collecte du soir, ou maintenant avec « Rédiger maintenant », si un modèle de langage est configuré.</p>}
          </section>
        </div>
      </section>

      <section className="account-grid" aria-label="Positions par compte">
        {detail.positions.map((position) => (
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

      <section className="content-grid">
        {canEdit && <RuleEditor instrumentId={instrumentId} rule={rule} onSaved={(saved) => setDetail(saved)} />}
        <section className="panel" aria-labelledby="events-title">
          <div className="panel-heading"><h2 id="events-title">Événements à venir</h2></div>
          {detail.events_upcoming.length === 0 ? <p className="muted-line">Aucun événement annoncé.</p> : (
            <ul className="run-list">
              {detail.events_upcoming.map((event) => (
                <li key={`${event.kind}-${event.date}`}><strong>{eventLabels[event.kind] ?? event.kind}</strong><span>{shortDay(event.date)}{event.amount ? ` · ${money(event.amount)}` : ""}</span></li>
              ))}
            </ul>
          )}
        </section>
      </section>

      <section className="panel" aria-labelledby="holding-news">
        <div className="panel-heading"><h2 id="holding-news">Actualités récentes</h2></div>
        <ArticleList articles={news} empty="Aucun article pertinent cette semaine." />
      </section>

      <section className="panel holdings-panel" aria-labelledby="holding-transactions">
        <div className="panel-heading holdings-heading"><h2 id="holding-transactions">Opérations</h2></div>
        {transactions.length === 0 ? <p className="muted-line">Aucune opération sur cette valeur.</p> : (
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Historique de la valeur (défilement)">
            <CardTable>
              <thead><tr><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Type</th><th scope="col">Quantité</th><th scope="col">Prix</th><th scope="col">Montant</th></tr></thead>
              <tbody>
                {transactions.map((tx) => (
                  <tr key={tx.id}>
                    <td>{shortDay(tx.date)}</td><td>{accountName(tx.account_id)}</td><td>{transactionLabels[tx.kind]}</td>
                    <td>{tx.quantity ? quantity(tx.quantity) : "—"}</td><td>{tx.unit_price ? money(tx.unit_price) : "—"}</td><td>{money(tradeAmount(tx))}</td>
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

function RuleEditor({ instrumentId, rule, onSaved }: { instrumentId: number; rule: HoldingRule | null; onSaved: (detail: HoldingDetail) => void }) {
  const [form, setForm] = useState<RuleForm>(() => toForm(rule));
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  // By content: the same levels loaded again must not wipe what is being typed.
  const saved = JSON.stringify(toForm(rule));
  useEffect(() => setForm(JSON.parse(saved) as RuleForm), [saved]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setMessage(null);
    const value = (text: string) => (text.trim() === "" ? null : Number(text));
    try {
      const saved = await request<HoldingDetail>(`/api/holdings/${instrumentId}/rule`, {
        method: "PUT",
        body: JSON.stringify({
          target_weight_pct: value(form.target_weight_pct), buy_below: value(form.buy_below), sell_above: value(form.sell_above),
          stop: value(form.stop), note: form.note.trim() || null,
        }),
      });
      onSaved(saved);
      setMessage({ ok: true, text: "Niveaux enregistrés." });
    } catch (failure) {
      setMessage({ ok: false, text: errorMessage(failure, "Les niveaux n'ont pas pu être enregistrés.") });
    } finally {
      setSaving(false);
    }
  }

  const field = (key: keyof RuleForm, label: string) => (
    <label>{label}<input type="number" step="any" min="0" value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })} /></label>
  );
  return (
    <section className="panel" aria-labelledby="rule-title">
      <div className="panel-heading"><h2 id="rule-title">Vos niveaux</h2></div>
      <form className="rule-form" aria-labelledby="rule-title" onSubmit={(event) => void submit(event)}>
        <div className="form-row">
          {field("buy_below", "Seuil d'achat (€)")}
          {field("sell_above", "Objectif de vente (€)")}
        </div>
        <div className="form-row">
          {field("stop", "Stop (€)")}
          {field("target_weight_pct", "Poids cible (%)")}
        </div>
        <label>Note<input maxLength={500} value={form.note} onChange={(event) => setForm({ ...form, note: event.target.value })} /></label>
        {message && <div className={message.ok ? "notice" : "alert"} role="status">{message.text}</div>}
        <button className="button button-primary" disabled={saving}>{saving ? "Enregistrement…" : "Enregistrer les niveaux"}</button>
      </form>
    </section>
  );
}
