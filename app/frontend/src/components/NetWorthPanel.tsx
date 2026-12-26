import { useCallback, useEffect, useState } from "react";
import { request, type BalanceHistory, type HistoryPoint } from "../api";
import { money, shortDay, signedMoney, trendClass } from "../format";
import HistoryChart from "./HistoryChart";
import PeriodPicker, { type Period } from "./PeriodPicker";

/** Change between the first and last known points; null when there is nothing to compare. */
export function change(points: HistoryPoint[]): number | null {
  return points.length < 2 ? null : Number(points[points.length - 1].amount) - Number(points[0].amount);
}

/** Evolution of the accounts over the chosen period (GET /api/accounts/history, ADR 0029). */
export function useBalanceHistory() {
  const [period, setPeriod] = useState<Period>("90");
  const [history, setHistory] = useState<BalanceHistory | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(async () => {
    try {
      setHistory(await request<BalanceHistory>(`/api/accounts/history${period === "all" ? "" : `?days=${period}`}`));
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, [period]);
  useEffect(() => { void load(); }, [load]);
  return { period, setPeriod, history, failed, load };
}

type Props = {
  /** Current net worth; null while it loads. */
  amount: string | number | null;
  incomplete: boolean;
  evolution: ReturnType<typeof useBalanceHistory>;
};

/** Net worth now, its change and its curve: top of Accueil and Comptes. */
export default function NetWorthPanel({ amount, incomplete, evolution }: Props) {
  const { period, setPeriod, history, failed } = evolution;
  const points = history?.net_worth ?? [];
  const delta = change(points);
  return (
    <section className="panel net-worth-panel" aria-labelledby="net-worth-title">
      <div className="panel-heading net-worth-heading">
        <div>
          <h2 id="net-worth-title">Patrimoine net</h2>
          <strong className="net-worth-amount">{amount === null ? "…" : money(amount)}</strong>
          {delta !== null && (
            <span className="net-worth-change">
              <strong className={trendClass(delta)}>{signedMoney(delta)}</strong> depuis le {shortDay(points[0].date)}
            </span>
          )}
        </div>
        <PeriodPicker value={period} onChange={setPeriod} />
      </div>
      {incomplete && <p className="muted-line">Certains soldes sont inconnus : le total est partiel.</p>}
      {failed ? <p className="muted-line">L'évolution n'a pas pu être chargée.</p>
        : history === null ? <div className="chart-empty">Chargement…</div>
        : <HistoryChart points={points} label="Évolution du patrimoine net" />}
    </section>
  );
}
