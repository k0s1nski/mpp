import { useEffect, useState } from "react";

export type Route =
  | { page: "portfolio" }
  | { page: "holding"; instrumentId: number }
  | { page: "transactions" }
  | { page: "news" }
  | { page: "import" }
  | { page: "settings" };

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#\/?/, "");
  const holding = /^holding\/(\d+)$/.exec(path);
  if (holding) return { page: "holding", instrumentId: Number(holding[1]) };
  if (path === "transactions" || path === "news" || path === "settings" || path === "import") return { page: path };
  return { page: "portfolio" };
}

export function routeHref(route: Route): string {
  if (route.page === "holding") return `#/holding/${route.instrumentId}`;
  if (route.page === "portfolio") return "#/";
  return `#/${route.page}`;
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
