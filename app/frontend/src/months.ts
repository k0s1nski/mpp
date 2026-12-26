/** Months as "YYYY-MM" strings. */
export function shiftMonth(month: string, step: number): string {
  const [year, number] = month.split("-").map(Number);
  const date = new Date(year, number - 1 + step, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

/** "novembre 2026", or "nov. 2026" when short. */
export function monthLabel(month: string, style: "long" | "short" = "long"): string {
  const [year, number] = month.split("-").map(Number);
  return new Date(year, number - 1, 1).toLocaleDateString("fr-FR", { month: style, year: "numeric" });
}

export function lastDay(month: string): string {
  const [year, number] = month.split("-").map(Number);
  return `${month}-${String(new Date(year, number, 0).getDate()).padStart(2, "0")}`;
}
