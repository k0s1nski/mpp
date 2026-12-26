import type { MonthFlow } from "../api";
import { money } from "../format";
import { monthLabel } from "../months";

type Props = { label: string; months: MonthFlow[]; current?: string; onSelect: (month: string) => void };

/** Income and spending side by side for each month; a month opens when chosen (ADR 0030). */
export default function MonthBars({ label, months, current, onSelect }: Props) {
  const largest = Math.max(1, ...months.flatMap((item) => [Number(item.income), Math.abs(Number(item.spending))]));
  const height = (amount: string) => ({ height: `${(Math.abs(Number(amount)) / largest) * 100}%` });
  return (
    <>
      <div className="legend month-legend"><span><i className="month-key income" /> Revenus</span><span><i className="month-key spending" /> Dépenses</span></div>
      <ul className="month-bars" aria-label={label}>
        {months.map((item) => {
          const text = `${monthLabel(item.month, "short")} : revenus ${money(item.income)}, dépenses ${money(Math.abs(Number(item.spending)))}`;
          return (
            <li key={item.month}>
              <button type="button" aria-label={text} title={text} aria-pressed={item.month === current} onClick={() => onSelect(item.month)}>
                <span className="month-plot" aria-hidden="true">
                  <span className="income" style={height(item.income)} />
                  <span className="spending" style={height(item.spending)} />
                </span>
                <span className="month-name" aria-hidden="true">{monthLabel(item.month, "short").split(" ")[0]}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}
