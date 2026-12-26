export type Period = "30" | "90" | "365" | "all";

const PERIODS: { value: Period; label: string }[] = [
  { value: "30", label: "1 mois" },
  { value: "90", label: "3 mois" },
  { value: "365", label: "1 an" },
  { value: "all", label: "Tout" },
];

export default function PeriodPicker({ value, onChange }: { value: Period; onChange: (period: Period) => void }) {
  return (
    <div className="segmented" role="group" aria-label="Période">
      {PERIODS.map((period) => (
        <button key={period.value} type="button" className={value === period.value ? "active" : undefined}
          aria-pressed={value === period.value} onClick={() => onChange(period.value)}>{period.label}</button>
      ))}
    </div>
  );
}
