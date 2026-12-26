import type { HistoryPoint } from "../api";
import { money, shortDay } from "../format";
import LineChart from "./LineChart";

/** Amount over time, saying which part is worked out rather than reported (ADR 0029). */
export default function HistoryChart({ points, label, height }: { points: HistoryPoint[]; label: string; height?: number }) {
  if (points.length < 2) return <p className="muted-line">L'évolution apparaîtra ici après quelques jours de relevés.</p>;
  const firstKnown = points.find((point) => !point.estimated);
  const estimated = points[0].estimated;
  return (
    <>
      <LineChart label={label} height={height} formatValue={(value) => money(value)}
        points={points.map((point) => ({ date: point.date, value: Number(point.amount) }))} />
      {estimated && (
        <p className="muted-line">
          {firstKnown ? `Avant le ${shortDay(firstKnown.date)}, montants estimés` : "Montants estimés"} d'après les mouvements et les valeurs connues.
        </p>
      )}
    </>
  );
}
