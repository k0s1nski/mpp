import { useEffect, useState, type FormEvent } from "react";
import { errorMessage, request, type Instrument } from "../api";
import { money, shortDay, today } from "../format";

type Nav = { date: string; nav: string };
type Props = { fund: Instrument; onClose: () => void; onSaved: () => Promise<void> | void };

/** Record the unit value printed on an Amundi statement (spec §5.6). */
export default function NavDialog({ fund, onClose, onSaved }: Props) {
  const [history, setHistory] = useState<Nav[]>([]);
  const [day, setDay] = useState(today());
  const [nav, setNav] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    request<Nav[]>(`/api/instruments/${fund.id}/nav`).then(setHistory).catch(() => setHistory([]));
  }, [fund.id]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      await request(`/api/instruments/${fund.id}/nav`, { method: "POST", body: JSON.stringify({ date: day, nav: Number(nav) }) });
      await onSaved();
      onClose();
    } catch (failure) {
      setError(errorMessage(failure, "La valeur liquidative n'a pas pu être enregistrée."));
    } finally {
      setSaving(false);
    }
  }

  const latest = history[history.length - 1];
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="position-modal" role="dialog" aria-modal="true" aria-labelledby="nav-form-title">
        <div className="modal-heading">
          <div>
            <p className="eyebrow">{fund.name}</p>
            <h2 id="nav-form-title">Valeur liquidative</h2>
          </div>
          <button className="icon-button" onClick={onClose} aria-label="Fermer">×</button>
        </div>
        <p className="muted-line">
          {latest ? <>Dernière valeur saisie : <strong>{money(latest.nav)}</strong> le {shortDay(latest.date)}</> : "Aucune valeur saisie pour l'instant."}
        </p>
        {error && <div className="alert" role="alert"><span>{error}</span></div>}
        <form onSubmit={(event) => void submit(event)}>
          <div className="form-row">
            <label>Date<input required type="date" max={today()} value={day} onChange={(event) => setDay(event.target.value)} /></label>
            <label>Valeur par part<input required type="number" step="any" min="0.000001" value={nav} onChange={(event) => setNav(event.target.value)} /></label>
          </div>
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>Annuler</button>
            <button className="button button-primary" disabled={saving}>{saving ? "Enregistrement…" : "Enregistrer"}</button>
          </div>
        </form>
      </section>
    </div>
  );
}
