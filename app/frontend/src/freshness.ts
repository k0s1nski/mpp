import type { Position } from "./api";
import { daysBetween, today } from "./format";

/** A last close up to this many calendar days old is current (covers weekends and a holiday). */
export const STALE_AFTER_DAYS = 4;

export type Freshness = "fresh" | "stale" | "missing";

export function positionFreshness(position: Position, onDay = today()): { state: Freshness; ageDays: number | null } {
  if (!position.current_price_date) return { state: "missing", ageDays: null };
  const ageDays = daysBetween(position.current_price_date, onDay);
  return { state: ageDays > STALE_AFTER_DAYS ? "stale" : "fresh", ageDays };
}

export function portfolioFreshness(positions: Position[], onDay = today()) {
  const states = positions.map((position) => positionFreshness(position, onDay).state);
  const dates = positions.map((position) => position.current_price_date).filter((date): date is string => Boolean(date)).sort();
  return {
    latestPriceDate: dates.length ? dates[dates.length - 1] : null,
    oldestPriceDate: dates.length ? dates[0] : null,
    fresh: states.filter((state) => state === "fresh").length,
    stale: states.filter((state) => state === "stale").length,
    missing: states.filter((state) => state === "missing").length,
  };
}
