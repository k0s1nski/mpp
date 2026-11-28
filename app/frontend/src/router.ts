import { useEffect, useState } from "react";

export type Route =
  | { page: "portfolio" }
  | { page: "holding"; stockId: number }
  | { page: "news" }
  | { page: "data" }
  | { page: "settings" };

export function parseRoute(hash: string): Route {
  const path = hash.replace(/^#\/?/, "");
  const holding = /^holding\/(\d+)$/.exec(path);
  if (holding) return { page: "holding", stockId: Number(holding[1]) };
  if (path === "news" || path === "data" || path === "settings") return { page: path };
  return { page: "portfolio" };
}

export function routeHref(route: Route): string {
  if (route.page === "holding") return `#/holding/${route.stockId}`;
  if (route.page === "portfolio") return "#/";
  return `#/${route.page}`;
}

export function navigate(route: Route): void {
  window.location.hash = routeHref(route);
}

export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  useEffect(() => {
    const update = () => {
      setRoute(parseRoute(window.location.hash));
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return route;
}
