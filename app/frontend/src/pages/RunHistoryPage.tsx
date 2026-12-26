import { useCallback, useEffect, useState } from "react";
import { errorMessage, request } from "../api";
import CardTable from "../components/CardTable";
import { dateTime, shortDay } from "../format";

type RunStatus = "running" | "success" | "partial" | "failed";
type Run = {
  id: number; job: string; trigger: "schedule" | "manual" | "api"; status: RunStatus;
  started_at: string | null; finished_at: string | null; stages: Record<string, string>;
};
type RunDetail = Omit<Run, "stages"> & {
  stages: { stage: string; status: string; started_at: string | null; finished_at: string | null;
    items_ok: number | null; items_failed: number | null; error_code: string | null }[];
  bank_syncs: { institution: string; status: string; accounts_updated: number; movements_new: number;
    movements_duplicate: number; balance_date: string | null; http_status: number | null;
    error_code: string | null; consent_days_left: number | null }[];
};

const RUN_STATUS: Record<RunStatus, [string, string]> = {
  running: ["En cours", "queued"], success: ["Réussie", "finished"], partial: ["Partielle", "warn"], failed: ["Échouée", "failed"],
};
const TRIGGERS: Record<Run["trigger"], string> = { schedule: "Planifiée", manual: "Manuelle", api: "Nouvel instrument" };
const STAGES: Record<string, string> = {
  banks: "Banques", prices: "Cours", benchmark: "Indice", news: "Actualités", signals: "Signaux",
  explanations: "Explications IA", purge: "Nettoyage de l'historique",
};
const STAGE_STATUS: Record<string, [string, string]> = {
  succeeded: ["OK", "finished"], failed: ["Échec", "failed"], running: ["En cours", "queued"],
};
const SYNC_STATUS: Record<string, [string, string]> = {
  success: ["OK", "finished"], partial: ["Partielle", "warn"], failed: ["Échec", "failed"],
  consent_expired: ["Accord expiré", "failed"], rate_limited: ["Limite atteinte", "warn"],
};
/** Error codes stay codes in the database; these are the ones worth a sentence. */
const ERRORS: Record<string, string> = {
  consent_expired: "l'accord bancaire a expiré : reliez à nouveau la banque depuis Comptes",
  access_refused: "Enable Banking refuse l'accès : vérifiez l'application et sa clé dans Réglages › Banques",
  rate_limited: "trop de requêtes vers la banque aujourd'hui, nouvel essai au prochain passage",
  not_configured: "Enable Banking n'est pas configuré",
};

function pill([label, tone]: [string, string]) {
  return <span className={`status-pill ${tone}`}>{label}</span>;
}

/** Réglages › Journal des exécutions (admins, ADR 0024): each run with its stages and bank syncs. */
export default function RunHistoryPage() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [open, setOpen] = useState<RunDetail | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setRuns(await request<Run[]>("/api/runs?limit=60"));
    } catch (failure) {
      setError(errorMessage(failure, "Le journal des exécutions est indisponible."));
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function show(id: number) {
    if (open?.id === id) { setOpen(null); return; }
    try {
      setOpen(await request<RunDetail>(`/api/runs/${id}`));
    } catch (failure) {
      setError(errorMessage(failure, "Le détail de cette exécution est indisponible."));
    }
  }

  return (
    <section className="panel settings-group" aria-labelledby="runs-title">
      <div className="panel-heading">
        <h2 id="runs-title">Journal des exécutions</h2>
        <button type="button" className="button button-quiet" onClick={() => void load()}>Actualiser</button>
      </div>
      <p className="muted-line">Collecte du soir et lancements manuels, gardés 24 mois.</p>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {runs === null ? <p className="table-state">Chargement…</p> : runs.length === 0 ? (
        <p className="table-state">Aucune exécution enregistrée.</p>
      ) : (
        <div className="table-scroll history-scroll">
          <CardTable className="history-table">
            <thead><tr><th><span className="sr-only">Détails</span></th><th>Début</th><th>Déclenchement</th><th>Statut</th><th>Étapes en échec</th></tr></thead>
            <tbody>
              {runs.map((run) => {
                const failedStages = Object.entries(run.stages).filter(([, status]) => status === "failed").map(([stage]) => STAGES[stage] ?? stage);
                return (
                  <tr key={run.id}>
                    <td>
                      <button type="button" className="button button-quiet" aria-expanded={open?.id === run.id}
                        onClick={() => void show(run.id)}>{open?.id === run.id ? "Masquer" : "Détails"}</button>
                    </td>
                    <td>{dateTime(run.started_at)}</td>
                    <td>{TRIGGERS[run.trigger] ?? run.trigger}</td>
                    <td>{pill(RUN_STATUS[run.status] ?? [run.status, ""])}</td>
                    <td>{failedStages.length ? failedStages.join(", ") : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </CardTable>
        </div>
      )}

      {open && (
        <div className="history-detail" role="region" aria-label={`Exécution du ${dateTime(open.started_at)}`}>
          <h3>Étapes</h3>
          <ul className="issue-list">
            {open.stages.map((stage) => (
              <li key={stage.stage}>
                {STAGES[stage.stage] ?? stage.stage} {pill(STAGE_STATUS[stage.status] ?? [stage.status, ""])}
                {stage.items_ok !== null && ` ${stage.items_ok} traités`}
                {stage.items_failed ? ` · ${stage.items_failed} en échec` : ""}
                {stage.error_code && ` · ${ERRORS[stage.error_code] ?? `erreur ${stage.error_code}`}`}
              </li>
            ))}
          </ul>
          {open.bank_syncs.length > 0 && (
            <>
              <h3>Banques</h3>
              <ul className="issue-list">
                {open.bank_syncs.map((sync, index) => (
                  <li key={index}>
                    {sync.institution} {pill(SYNC_STATUS[sync.status] ?? [sync.status, ""])}
                    {` ${sync.accounts_updated} comptes · ${sync.movements_new} mouvements nouveaux · ${sync.movements_duplicate} déjà connus`}
                    {sync.balance_date && ` · solde du ${shortDay(sync.balance_date)}`}
                    {sync.consent_days_left !== null && ` · accord : ${sync.consent_days_left} j restants`}
                    {sync.error_code && ` · ${ERRORS[sync.error_code] ?? `erreur ${sync.error_code}`}`}
                    {sync.http_status && ` (HTTP ${sync.http_status})`}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}
    </section>
  );
}
