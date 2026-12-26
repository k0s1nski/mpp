import { useLayoutEffect, useRef, type ComponentPropsWithoutRef } from "react";

/**
 * A table that becomes one card per row on a phone (`.card-table` in style.css).
 * Each cell takes its column's title as a label, so no page repeats its headings.
 */
export default function CardTable({ className = "", children, ...rest }: ComponentPropsWithoutRef<"table">) {
  const table = useRef<HTMLTableElement>(null);
  useLayoutEffect(() => {
    const titles = Array.from(table.current?.tHead?.rows[0]?.cells ?? [], (cell) => (cell.querySelector(".sr-only") ? "" : cell.textContent ?? ""));
    for (const body of Array.from(table.current?.tBodies ?? [])) {
      for (const row of Array.from(body.rows)) {
        Array.from(row.cells).forEach((cell, index) => { cell.dataset.label = titles[index] ?? ""; });
      }
    }
  });
  return <table ref={table} className={`card-table ${className}`.trim()} {...rest}>{children}</table>;
}
