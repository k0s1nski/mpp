import { useState, type FormEvent } from "react";

import { request } from "../api";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import ConfirmDialog from "../components/ConfirmDialog";

/** What the API says about a secret: never its value (ADR 0023). */
export type SecretState = {
  set: boolean;
  set_at: string | null;
  hint: string | null;
  source: "app" | "file";
};

type Props = {
  settingKey: string;
  label: string;
  inputId: string;
  describedBy: string;
  state: SecretState;
  onSaved: () => Promise<void>;
};

const savedDate = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "long", year: "numeric" });

export function secretSummary(state: SecretState): string {
  const parts = [state.set_at ? `Enregistrée le ${savedDate.format(new Date(state.set_at))}` : "Enregistrée"];
  if (state.hint) parts.push(`se termine par ${state.hint}`);
  return parts.join(" · ");
}

/**
 * One write-only secret: saved on its own with a recent TOTP check, never shown again.
 * A secret provided by the server (mounted file) is locked here.
 */
export default function SecretSetting({ settingKey, label, inputId, describedBy, state, onSaved }: Props) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmClear, setConfirmClear] = useState(false);
  const sensitive = useSensitiveAction(setError);

  async function put(value: string | null) {
    setError("");
    setBusy(true);
    try {
      await sensitive.run(async (headers) => {
        await request<void>(`/api/settings/${settingKey}`, { method: "PUT", headers, body: JSON.stringify({ value }) });
        setDraft("");
        setEditing(false);
        setConfirmClear(false);
        await onSaved();
      });
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (draft.trim()) void put(draft.trim());
  }

  if (state.source === "file") {
    return (
      <div className="secret-state">
        <span className="status-pill fresh">Fournie par le serveur</span>
        <small>Définie par un fichier monté sur le serveur ; elle se change seulement là.</small>
      </div>
    );
  }

  return (
    <div className="secret-setting">
      {state.set && !editing ? (
        <div className="secret-state">
          <span className="status-pill fresh">{secretSummary(state)}</span>
          <button type="button" className="text-button" onClick={() => setEditing(true)}>Remplacer</button>
          <button type="button" className="text-button danger" onClick={() => setConfirmClear(true)}>Supprimer</button>
        </div>
      ) : (
        <form className="secret-control" onSubmit={submit}>
          <input id={inputId} type="password" autoComplete="new-password" aria-describedby={describedBy || undefined}
            placeholder={state.set ? "Nouvelle clé" : "Collez la clé ici"} value={draft}
            onChange={(event) => setDraft(event.target.value)} />
          <button className="button button-primary" disabled={busy || !draft.trim()}>
            {busy ? "Enregistrement…" : "Enregistrer la clé"}
          </button>
          {state.set && (
            <button type="button" className="text-button" onClick={() => { setEditing(false); setDraft(""); }}>Annuler</button>
          )}
        </form>
      )}
      <p className="setting-help">Chiffrée en base, jamais réaffichée. La changer demande un code de sécurité récent.</p>
      {error && <p className="setting-error" role="alert">{error}</p>}
      {confirmClear && (
        <ConfirmDialog title={`Supprimer la ${label.charAt(0).toLowerCase()}${label.slice(1)} ?`} confirmLabel="Supprimer" danger busy={busy}
          onConfirm={() => void put(null)} onClose={() => setConfirmClear(false)}>
          <p className="muted-line">Le modèle d'IA ne pourra plus être appelé tant qu'une nouvelle clé n'est pas enregistrée.</p>
        </ConfirmDialog>
      )}
      {sensitive.prompt}
    </div>
  );
}
