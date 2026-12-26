const LOCALE = "fr-FR";
const NBSP = " ";

/** API money and quantities are decimal strings; null stays null. */
export function num(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : null;
}

/** "1 234,50" or "1234.5" typed by the owner, as the API's "1234.50"; null when it is not an amount. */
export function parseAmount(text: string): string | null {
  const cleaned = text.replace(/[\s\u202f€]/g, "").replace(",", ".");
  return /^-?\d+(\.\d{1,2})?$/.test(cleaned) ? cleaned : null;
}

export function money(value: string | number | null | undefined, currency = "EUR"): string {
  const parsed = num(value);
  if (parsed === null) return "—";
  return new Intl.NumberFormat(LOCALE, { style: "currency", currency, maximumFractionDigits: 2, minimumFractionDigits: 2 }).format(parsed);
}

export function signedMoney(value: string | number | null | undefined, currency = "EUR"): string {
  const parsed = num(value);
  if (parsed === null) return "—";
  return `${parsed > 0 ? "+" : ""}${money(parsed, currency)}`;
}

function decimal(value: number, digits: number): string {
  return new Intl.NumberFormat(LOCALE, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
}

/** A fraction (0.084) as a signed percentage ("+8,4 %"). */
export function ratio(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return "—";
  const percentValue = value * 100;
  return `${percentValue > 0 ? "+" : ""}${decimal(percentValue, digits)}${NBSP}%`;
}

/** A percentage value ("71.79") as "71,8 %". */
export function weight(value: string | number | null | undefined, digits = 1): string {
  const parsed = num(value);
  return parsed === null ? "—" : `${decimal(parsed, digits)}${NBSP}%`;
}

export function quantity(value: string | number | null | undefined): string {
  const parsed = num(value);
  return parsed === null ? "—" : new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 6 }).format(parsed);
}

/** What an operation moved: its amount, or quantity × price for a trade recorded without one (fees apart). */
export function tradeAmount(tx: { amount: string | null; quantity: string | null; unit_price: string | null }): number | null {
  const [amount, count, price] = [num(tx.amount), num(tx.quantity), num(tx.unit_price)];
  if (amount !== null) return amount;
  return count === null || price === null ? null : count * price;
}

export function trendClass(value: string | number | null | undefined): string {
  const parsed = num(value);
  if (parsed === null || parsed === 0) return "";
  return parsed < 0 ? "negative" : "positive";
}

/** Parse a YYYY-MM-DD string as a local calendar date (no timezone shift). */
export function parseDay(day: string): Date {
  const [year, month, date] = day.slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, date);
}

export function toDay(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

export function today(): string {
  return toDay(new Date());
}

export function longDay(day: string): string {
  return parseDay(day).toLocaleDateString(LOCALE, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function shortDay(day: string): string {
  return parseDay(day).toLocaleDateString(LOCALE, { day: "numeric", month: "short", year: "numeric" });
}

/** Dates inside a stored text (a signal's reason, a generated summary) written the French way. */
export function frenchDates(text: string): string {
  return text.replace(/\b\d{4}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b/g, shortDay);
}

export function daysBetween(fromDay: string, toDayValue: string): number {
  return Math.round((parseDay(toDayValue).getTime() - parseDay(fromDay).getTime()) / 86_400_000);
}

export function ageLabel(days: number): string {
  if (days <= 0) return "aujourd'hui";
  if (days === 1) return "hier";
  return `il y a ${days} jours`;
}

export function dateTime(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString(LOCALE, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}
