import { useEffect, useState } from "react";

export type Route =
  | { page: "home" }
  | { page: "portfolio" }
  | { page: "holding"; instrumentId: number }
  | { page: "transactions" }
  | { page: "news" }
  | { page: "import" }
  | { page: "accounts" }
  | { page: "cashflow" }
  | { page: "income" }
  | { page: "report" }
  | { page: "assistant" }
  | { page: "settings" };

export function parseRoute(hash: string): Route {
  // "#/accounts?banque=liee": the query is for the page, not the route.
  const path = hash.replace(/^#\/?/, "").split("?")[0];
  const holding = /^holding\/(\d+)$/.exec(path);
  if (holding) return { page: "holding", instrumentId: Number(holding[1]) };
  if (["portfolio", "transactions", "news", "settings", "import", "accounts", "cashflow", "income", "report", "assistant"].includes(path)) return { page: path } as Route;
  return { page: "home" };
}

export function routeHref(route: Route): string {
  if (route.page === "holding") return `#/holding/${route.instrumentId}`;
  if (route.page === "home") return "#/";
  return `#/${route.page}`;
}

/** Account asked for in the address ("#/cashflow?compte=3"), as a select value. */
export function askedAccount(): string {
  const id = new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("compte") ?? "";
  return /^\d+$/.test(id) ? id : "";
}

export function navigate(route: Route): void {
  window.location.hash = routeHref(route);
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseRoute(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
