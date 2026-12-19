import { useEffect, useId, useRef, type ReactNode } from "react";

type Props = {
  title: string;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  children?: ReactNode;
  onConfirm: () => void;
  onClose: () => void;
};

/** A small modal asking to confirm one action (never a browser alert). */
export default function ConfirmDialog({ title, confirmLabel, danger, busy, children, onConfirm, onClose }: Props) {
  const titleId = useId();
  const cancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    cancel.current?.focus();
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="position-modal confirm-modal" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-heading"><h2 id={titleId}>{title}</h2></div>
        {children}
        <div className="modal-actions">
          <button ref={cancel} type="button" className="button button-quiet" onClick={onClose}>Annuler</button>
          <button type="button" className={`button ${danger ? "button-danger" : "button-primary"}`} disabled={busy} onClick={onConfirm}>{confirmLabel}</button>
        </div>
      </section>
    </div>
  );
}
