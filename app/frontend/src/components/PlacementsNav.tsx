import { routeHref, type Route } from "../router";

const SECTIONS: { route: Route; label: string }[] = [
  { route: { page: "portfolio" }, label: "Positions" },
  { route: { page: "transactions" }, label: "Opérations" },
  { route: { page: "income" }, label: "Revenus et frais" },
  { route: { page: "news" }, label: "Actualités" },
];

/** Pages of the « Placements » menu entry. */
export const PLACEMENT_PAGES: Route["page"][] = SECTIONS.map((section) => section.route.page);

export default function PlacementsNav({ current }: { current: Route["page"] }) {
  return (
    <nav className="section-tabs" aria-label="Placements">
      {SECTIONS.map(({ route, label }) => (
        <a key={route.page} href={routeHref(route)} aria-current={current === route.page ? "page" : undefined}>{label}</a>
      ))}
    </nav>
  );
}
