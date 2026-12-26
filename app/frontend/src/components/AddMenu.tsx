import { useEffect, useRef, useState } from "react";
import { routeHref } from "../router";

/** « Ajouter » in the top bar: an operation, an account, or a statement to import. */
export default function AddMenu({ onAddOperation }: { onAddOperation: () => void }) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => { if (!menuRef.current?.contains(event.target as Node)) setOpen(false); };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      buttonRef.current?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const close = () => setOpen(false);
  return (
    <div className="add-menu" ref={menuRef}>
      <button ref={buttonRef} type="button" className="button button-primary" aria-expanded={open} aria-controls="add-menu-list" onClick={() => setOpen(!open)}>Ajouter</button>
      {open && (
        <ul id="add-menu-list" className="add-menu-list">
          <li><button type="button" onClick={() => { close(); onAddOperation(); }}>Une opération</button></li>
          <li><a href={`${routeHref({ page: "accounts" })}?ajouter=1`} onClick={close}>Un compte</a></li>
          <li><a href={routeHref({ page: "import" })} onClick={close}>Un relevé à importer</a></li>
        </ul>
      )}
    </div>
  );
}
