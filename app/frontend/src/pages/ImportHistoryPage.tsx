import { useCallback, useEffect, useState } from "react";
import { ApiError, errorMessage, request } from "../api";
import CardTable from "../components/CardTable";
import { useCanEdit } from "../auth/currentUser";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import ConfirmDialog from "../components/ConfirmDialog";
import { dateTime, shortDay } from "../format";
import { CODES, SOURCES, type Source } from "./ImportPage";

type Status = "previewed" | "confirmed" | "discarded" | "failed" | "reverted";
type Counts = { total: number; created: number; duplicate: number; ignored: number; to_review: number; error: number };
type ImportSummary = {
  id: number; source: Source; status: Status; file_name: string; file_size: number;
  period_start: string | null; period_end: string | null; counts: Counts; error_code: string | null;
  created_at: string | null; confirmed_at: string | null; reverted_at: string | null;
};
type ImportDetail = ImportSummary & {
  issues: { row_number: number; code: string; severity: "info" | "warning" | "error"; resolved: boolean }[];
  revertable: boolean;
};
type Blocking = { transaction_id: number; account_id: number; date: string; kind: string; import_batch_id: number | null };

const STATUS_LABELS: Record<Status, string> = {
  previewed: "Aperçu non confirmé", confirmed: "Importé", discarded: "Abandonné", failed: "Refusé", reverted: "Annulé",
};
const STATUS_CLASS: Record<Status, string> = { previewed: "queued", confirmed: "finished", discarded: "", failed: "failed", reverted: "" };
const SOURCE_SHORT: Record<Source, string> = {
  trade_republic_csv: "Trade Republic", amundi_operations: "Amundi · opérations", amundi_positions: "Amundi · Mes avoirs",
};
const OUTGOING_LABELS: Record<string, string> = { sell: "la vente", transfer_out: "l'arbitrage (sortie)" };

function blockingMessage(rows: Blocking[]): string {
  const parts = rows.map((row) => {
    const what = OUTGOING_LABELS[row.kind] ?? "l'opération";
    const origin = row.import_batch_id ? ` (import n° ${row.import_batch_id})` : " (saisie manuelle)";
    return `${what} du ${shortDay(row.date)}${origin}`;
  });
  return `Impossible d'annuler cet import : ${parts.join(", ")} utilise des titres qu'il a apportés. `
    + "Supprimez ou corrigez d'abord cette opération, puis recommencez. Rien n'a été modifié.";
}

const REVERT_CODES: Record<string, string> = {
  import_not_revertable: "Seul un import confirmé peut être annulé.",
  opening_replaced: "Impossible d'annuler cet import : il a recalculé des positions d'ouverture Amundi posées par un import précédent, qui seraient perdues. Rien n'a été modifié.",
  import_not_found: "Cet import n'existe plus ou ne vous est pas visible.",
};

/** Imports › Historique (ADR 0024): every import with its outcome, its issues and "Annuler l'import". */
export default function ImportHistoryPage({ refreshKey = 0, onReverted }: { refreshKey?: number; onReverted?: () => void }) {
  const canEdit = useCanEdit();
  const [items, setItems] = useState<ImportSummary[] | null>(null);
  const [source, setSource] = useState<"" | Source>("");
  const [status, setStatus] = useState<"" | Status>("");
  const [error, setError] = useState("");
  const [open, setOpen] = useState<ImportDetail | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const sensitive = useSensitiveAction(setError);

  const load = useCallback(async () => {
    const query = new URLSearchParams();
    if (source) query.set("source", source);
    if (status) query.set("status", status);
    try {
      setItems(await request<ImportSummary[]>(`/api/imports${query.size ? `?${query}` : ""}`));
    } catch (failure) {
      setError(errorMessage(failure, "L'historique des imports est indisponible."));
    }
  }, [source, status]);

  useEffect(() => { void load(); }, [load, refreshKey]);

  async function show(id: number) {
    if (open?.id === id) { setOpen(null); return; }
    setError("");
    try {
      setOpen(await request<ImportDetail>(`/api/imports/${id}`));
    } catch (failure) {
      setError(errorMessage(failure, "Le détail de cet import est indisponible."));
    }
  }

  async function revert() {
    if (!open) return;
    const target = open;
    setBusy(true);
    setError("");
    setConfirming(false);
    await sensitive.run(async (headers) => {
      try {
        await request<void>(`/api/imports/${target.id}/revert`, { method: "POST", headers });
      } catch (failure) {
        if (failure instanceof ApiError && failure.code === "revert_blocked") {
          const detail = failure.detail as { blocking?: Blocking[] } | null;
          setError(blockingMessage(detail?.blocking ?? []));
          return;
        }
        if (failure instanceof ApiError && failure.code && REVERT_CODES[failure.code]) {
          setError(REVERT_CODES[failure.code]);
          return;
        }
        throw failure;
      }
      setNotice(`Import n° ${target.id} annulé : ses ${target.counts.created} lignes ont été retirées.`);
      setOpen(null);
      await load();
      onReverted?.();
    });
    setBusy(false);
  }

  return (
    <section className="panel" aria-labelledby="import-history-title">
      <div className="panel-heading">
        <h2 id="import-history-title">Historique</h2>
        <div className="history-filters">
          <label>Source
            <select value={source} onChange={(event) => setSource(event.target.value as "" | Source)}>
              <option value="">Toutes</option>
              {SOURCES.map((item) => <option key={item.value} value={item.value}>{SOURCE_SHORT[item.value]}</option>)}
            </select>
          </label>
          <label>Statut
            <select value={status} onChange={(event) => setStatus(event.target.value as "" | Status)}>
              <option value="">Tous</option>
              {(Object.keys(STATUS_LABELS) as Status[]).map((value) => <option key={value} value={value}>{STATUS_LABELS[value]}</option>)}
            </select>
          </label>
        </div>
      </div>
      {notice && <p className="muted-line" role="status">{notice}</p>}
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {items === null ? <p className="table-state">Chargement…</p> : items.length === 0 ? (
        <p className="table-state">Aucun import pour l'instant.</p>
      ) : (
        <div className="table-scroll history-scroll">
          <CardTable className="history-table">
            <thead>
              <tr><th><span className="sr-only">Détails</span></th><th>Date</th><th>Source</th><th>Fichier</th><th>Période</th><th>Statut</th><th>Nouvelles</th><th>Doublons</th><th>Ignorées</th><th>À revoir</th></tr>
            </thead>
            <tbody>
              {items.map((item) => (
                <tr key={item.id}>
                  <td>
                    <button type="button" className="button button-quiet" aria-expanded={open?.id === item.id}
                      onClick={() => void show(item.id)}>{open?.id === item.id ? "Masquer" : "Détails"}</button>
                  </td>
                  <td>{dateTime(item.created_at)}</td>
                  <td>{SOURCE_SHORT[item.source]}</td>
                  <td>{item.file_name}</td>
                  <td>{item.period_start ? `${shortDay(item.period_start)}${item.period_end && item.period_end !== item.period_start ? ` → ${shortDay(item.period_end)}` : ""}` : "—"}</td>
                  <td><span className={`status-pill ${STATUS_CLASS[item.status]}`}>{STATUS_LABELS[item.status]}</span></td>
                  <td>{item.status === "confirmed" || item.status === "reverted" ? item.counts.created : "—"}</td>
                  <td>{item.counts.duplicate}</td>
                  <td>{item.counts.ignored}</td>
                  <td>{item.counts.to_review + item.counts.error}</td>
                </tr>
              ))}
            </tbody>
          </CardTable>
        </div>
      )}

      {open && (
        <div className="history-detail" aria-label={`Import n° ${open.id}`} role="region">
          <h3>Import n° {open.id} · {SOURCE_SHORT[open.source]}</h3>
          {open.error_code && <p className="muted-line">Refusé : {CODES[open.error_code] ?? open.error_code}</p>}
          {open.issues.length === 0 ? <p className="muted-line">Aucune ligne à revoir.</p> : (
            <ul className="issue-list">
              {open.issues.map((issue) => (
                <li key={`${issue.row_number}-${issue.code}`}>Ligne {issue.row_number} : {CODES[issue.code] ?? issue.code}</li>
              ))}
            </ul>
          )}
          {open.revertable && canEdit && (
            <div className="panel-actions">
              <button type="button" className="button button-danger" disabled={busy} onClick={() => setConfirming(true)}>Annuler l'import</button>
            </div>
          )}
        </div>
      )}

      {confirming && open && (
        <ConfirmDialog title="Annuler cet import ?" confirmLabel="Annuler l'import" danger busy={busy}
          onConfirm={() => void revert()} onClose={() => setConfirming(false)}>
          <p>Les {open.counts.created} lignes créées par l'import n° {open.id} seront retirées. Les autres imports et vos saisies ne changent pas.</p>
        </ConfirmDialog>
      )}
      {sensitive.prompt}
    </section>
  );
}
