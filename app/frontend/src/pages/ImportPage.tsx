import { useRef, useState, type DragEvent, type FormEvent } from "react";
import type { AppState } from "../App";
import { ApiError, errorMessage, request, type Account } from "../api";
import CardTable from "../components/CardTable";
import { useCanEdit } from "../auth/currentUser";
import { money, quantity, shortDay, tradeAmount } from "../format";
import ImportHistoryPage from "./ImportHistoryPage";

export type Source = "trade_republic_csv" | "amundi_operations" | "amundi_positions";
type Choice = Source | "auto";
type Key = "cto" | "pea" | "pee" | "peg" | "pereco";

type Preview = {
  batch_id: number;
  source: Source;
  /** The export was recognised from its columns (ADR 0025). */
  detected?: boolean;
  as_of?: string | null;
  /** Every line type has its account and no opening cost is asked: one click confirms. */
  ready?: boolean;
  rows_total: number;
  new: number;
  duplicates: number;
  ignored: number;
  period_start: string | null;
  period_end: string | null;
  warnings: { row_number: number; code: string; severity: "info" | "warning" | "error" }[];
  targets: { key: Key; suggested_account_id: number | null }[];
  rows: {
    row_number: number; key: Key; kind: string; date: string; name: string | null; isin: string | null;
    quantity: string | null; unit_price: string | null; amount: string | null; unlock_date: string | null; duplicate: boolean;
  }[];
  positions: { key: Key; name: string; units: string; nav: string | null; unlock_date: string | null }[];
  openings: { index: number; key: Key; name: string; units: string; nav: string | null; unlock_date: string | null }[];
};
type Result = { created: number; duplicates: number; ignored: number; refreshing?: boolean };

const AUTO = { value: "auto" as const, label: "Détection automatique (recommandé)", accept: ".csv,text/csv,.xlsb,.xlsx" };

export const SOURCES: { value: Source; label: string; accept: string }[] = [
  { value: "trade_republic_csv", label: "Trade Republic · export des transactions (CSV)", accept: ".csv,text/csv" },
  { value: "amundi_operations", label: "Amundi · journal des opérations (Excel)", accept: ".xlsb,.xlsx" },
  { value: "amundi_positions", label: "Amundi · Mes avoirs par échéance (Excel)", accept: ".xlsb,.xlsx" },
];

const KEY_LABELS: Record<Key, string> = { cto: "Compte-titres", pea: "PEA", pee: "PEE", peg: "PEG", pereco: "PERECO" };
const KIND_LABELS: Record<string, string> = {
  buy: "Achat", sell: "Vente", dividend: "Dividende", fee: "Frais", transfer_in: "Arbitrage (entrée)", transfer_out: "Arbitrage (sortie)",
};

/** Codes from the API, in French. The API never sends values from the file. */
export const CODES: Record<string, string> = {
  unknown_header: "Les colonnes de ce fichier ne correspondent pas à ce format.",
  not_a_workbook: "Ce fichier n'est pas un classeur Excel.",
  not_a_csv: "Ce fichier n'est pas un CSV lisible.",
  not_utf8: "Ce fichier n'est pas un CSV lisible.",
  unknown_format: "Ce fichier n'est ni un export Trade Republic ni un fichier Amundi reconnu. Choisissez le format à la main.",
  file_too_large: "Le fichier dépasse 10 Mo.",
  as_of_missing: "Indiquez la date du relevé « Mes avoirs ».",
  unknown_type: "type d'opération inconnu, ligne ignorée",
  unknown_plan: "dispositif inconnu, ligne ignorée",
  unpaired_delivery: "livraison de titres sans contrepartie",
  invalid_date: "date illisible",
  invalid_number: "nombre illisible",
  history_exceeds_snapshot: "l'historique dépasse les avoirs : vérifiez les deux fichiers",
  account_missing: "Choisissez un compte pour chaque type de ligne.",
  account_kind_mismatch: "Un compte choisi ne correspond pas au type de ligne.",
  opening_cost_missing: "Indiquez le coût de chaque position d'ouverture.",
  negative_holdings: "L'import ferait passer une quantité détenue sous zéro : rien n'a été enregistré. Pour Amundi, importez d'abord « Mes avoirs par échéance ».",
  file_changed: "Le fichier a changé depuis la prévisualisation. Recommencez.",
  import_not_pending: "Cet import a déjà été traité.",
};

function codeMessage(failure: unknown, fallback: string): string {
  if (failure instanceof ApiError && failure.code && CODES[failure.code]) return CODES[failure.code];
  return errorMessage(failure, fallback);
}

function accepts(account: Account, key: Key): boolean {
  if (key === "cto" || key === "pea") return account.kind === key;
  return account.kind === "employee_savings" && (!account.plan || account.plan === key);
}

function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export default function ImportPage({ accounts, reload }: AppState) {
  const canEdit = useCanEdit();
  const [source, setSource] = useState<Choice>("auto");
  const [asOf, setAsOf] = useState(today);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Partial<Record<Key, string>>>({});
  const [costs, setCosts] = useState<Record<number, string>>({});
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  // Bumped after each preview, confirm or discard so the history below shows it.
  const [historyKey, setHistoryKey] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  function choose(next: File | null) {
    setFile(next);
    setPreview(null);
    setResult(null);
    setError("");
    // ADR 0025: choosing the file is enough; the preview follows at once.
    if (next && (source !== "amundi_positions" || asOf)) void previewFile(next, source, asOf);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    choose(event.dataTransfer.files[0] ?? null);
  }

  async function runPreview(event: FormEvent) {
    event.preventDefault();
    if (file) await previewFile(file, source, asOf);
  }

  async function previewFile(chosen: File, kind: Choice, day: string) {
    setBusy(true);
    setError("");
    setResult(null);
    const form = new FormData();
    form.append("file", chosen);
    form.append("source", kind);
    if (kind === "amundi_positions") form.append("as_of", day);
    try {
      const data = await request<Preview>("/api/imports/preview", { method: "POST", body: form });
      setPreview(data);
      if (data.as_of) setAsOf(data.as_of);
      setHistoryKey((key) => key + 1);
      setMapping(Object.fromEntries(data.targets.map((t) => [t.key, t.suggested_account_id ? String(t.suggested_account_id) : ""])));
      setCosts(Object.fromEntries(data.openings.map((o) => [o.index, o.nav ? (Number(o.units) * Number(o.nav)).toFixed(2) : ""])));
    } catch (failure) {
      setError(codeMessage(failure, "Le fichier n'a pas pu être lu."));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!preview || !file) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    form.append("mapping", JSON.stringify(Object.fromEntries(Object.entries(mapping).filter(([, id]) => id).map(([key, id]) => [key, Number(id)]))));
    form.append("opening_costs", JSON.stringify(Object.fromEntries(Object.entries(costs).map(([index, cost]) => [index, cost.replace(",", ".").replace(/\s/g, "")]))));
    try {
      const data = await request<Result>(`/api/imports/${preview.batch_id}/confirm`, { method: "POST", body: form });
      setResult(data);
      setPreview(null);
      setFile(null);
      await reload();
    } catch (failure) {
      setError(codeMessage(failure, "L'import n'a pas pu être enregistré."));
      if (failure instanceof ApiError && failure.code === "negative_holdings") setPreview(null);
    } finally {
      setBusy(false);
      setHistoryKey((key) => key + 1);
    }
  }

  /** No account fits a kind of line yet (first import): create it with a clear default name. */
  async function createAccount(key: Key) {
    const broker = (preview?.source ?? source) === "trade_republic_csv" ? "Trade Republic" : "Amundi";
    const body = key === "cto" || key === "pea"
      ? { name: `${broker} ${KEY_LABELS[key]}`, kind: key, broker }
      : { name: `${broker} ${KEY_LABELS[key]}`, kind: "employee_savings", plan: key, broker };
    setBusy(true);
    setError("");
    try {
      const created = await request<Account>("/api/accounts", { method: "POST", body: JSON.stringify(body) });
      await reload();
      setMapping((current) => ({ ...current, [key]: String(created.id) }));
    } catch (failure) {
      setError(errorMessage(failure, "Le compte n'a pas pu être créé."));
    } finally {
      setBusy(false);
    }
  }

  async function discard() {
    if (!preview) return;
    try {
      await request(`/api/imports/${preview.batch_id}`, { method: "DELETE" });
    } catch {
      // The preview is dropped on the page either way; the journal keeps it as "previewed".
    }
    choose(null);
    setHistoryKey((key) => key + 1);
  }

  const sourceInfo = source === "auto" ? AUTO : SOURCES.find((item) => item.value === source)!;
  const detectedLabel = preview?.detected ? SOURCES.find((item) => item.value === preview.source)?.label : null;
  const ready = preview !== null && preview.targets.every((t) => mapping[t.key])
    && preview.openings.every((o) => /^\d+([.,]\d{1,2})?$/.test((costs[o.index] ?? "").trim()));

  return (
    <>
      <section className="page-heading">
        <div>
          <h1>Importer un relevé</h1>
          <p className="subtitle">Trade Republic et Amundi. Le fichier est lu puis oublié : seule son empreinte est gardée.</p>
        </div>
      </section>

      {!canEdit ? <p className="muted-line">Votre rôle ne permet pas d'importer.</p> : (
        <section className="panel" aria-labelledby="import-file-title">
          <div className="panel-heading"><h2 id="import-file-title">Fichier</h2></div>
          <form className="import-form" onSubmit={(event) => void runPreview(event)}>
            {source === "amundi_positions" && (
              <div className="field">
                <label htmlFor="import-as-of">Date du relevé</label>
                <input id="import-as-of" type="date" value={asOf} max={today()} onChange={(event) => setAsOf(event.target.value)} required />
              </div>
            )}
            <div className="drop-zone" role="group" aria-label="Déposer le fichier" onDragOver={(event) => event.preventDefault()} onDrop={onDrop}>
              <span>{file ? file.name : "Déposez le fichier ici ou"}</span>
              <label className="button button-quiet button-small">
                Choisir un fichier
                <input ref={input} className="sr-only" type="file" accept={sourceInfo.accept} onChange={(event) => choose(event.target.files?.[0] ?? null)} />
              </label>
            </div>
            {file && !preview && <button className="button button-primary" type="submit" disabled={busy}>{busy ? "Lecture…" : "Lire le fichier"}</button>}
            <details className="import-format">
              <summary>Le format n'est pas reconnu ?</summary>
              <div className="field">
                <label htmlFor="import-source">Format</label>
                <select id="import-source" value={source} onChange={(event) => { setSource(event.target.value as Choice); setFile(null); setPreview(null); setResult(null); setError(""); }}>
                  {[AUTO, ...SOURCES].map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
                </select>
              </div>
            </details>
          </form>
          {error && <div className="alert" role="alert"><span>{error}</span></div>}
          {result && (
            <div className="notice" role="status">
              Import terminé : {result.created} {result.created > 1 ? "lignes ajoutées" : "ligne ajoutée"}, {result.duplicates} déjà {result.duplicates > 1 ? "présentes" : "présente"}, {result.ignored} {result.ignored > 1 ? "ignorées" : "ignorée"}.
              {result.refreshing && " Les cours et les signaux se mettent à jour en arrière-plan."}
            </div>
          )}
        </section>
      )}

      {preview && (
        <section className="panel" aria-labelledby="import-preview-title">
          <div className="panel-heading"><h2 id="import-preview-title">Aperçu</h2></div>
          {detectedLabel && <p className="muted-line">Format reconnu : {detectedLabel}.</p>}
          {preview.detected && preview.source === "amundi_positions" && file && (
            <div className="field">
              <label htmlFor="import-detected-as-of">Date du relevé « Mes avoirs »</label>
              <input id="import-detected-as-of" type="date" value={asOf} max={today()}
                onChange={(event) => { setAsOf(event.target.value); if (event.target.value) void previewFile(file, "amundi_positions", event.target.value); }} />
            </div>
          )}
          {preview.ready && (
            <div className="notice import-ready" role="status">
              <span>Tout est prêt : les comptes sont ceux de votre dernier import.</span>
              <button className="button button-primary button-small" type="button" onClick={() => void confirm()} disabled={busy}>Importer maintenant</button>
            </div>
          )}
          <p className="import-summary" role="status">
            {preview.new} {preview.new > 1 ? "nouvelles lignes" : "nouvelle ligne"} · {preview.duplicates} déjà {preview.duplicates > 1 ? "importées" : "importée"} · {preview.ignored} {preview.ignored > 1 ? "mouvements d'espèces ignorés" : "mouvement d'espèces ignoré"}
            {preview.period_start && <> · du {shortDay(preview.period_start)} au {shortDay(preview.period_end ?? preview.period_start)}</>}
          </p>

          {preview.warnings.length > 0 && (
            <ul className="import-warnings" aria-label="Lignes à vérifier">
              {preview.warnings.map((w, index) => (
                <li key={index} className={w.severity}>{w.row_number ? `Ligne ${w.row_number} : ` : ""}{CODES[w.code] ?? w.code}</li>
              ))}
            </ul>
          )}

          <div className="form-row">
            {preview.targets.map((target) => (
              <div className="field" key={target.key}>
                <label htmlFor={`import-account-${target.key}`}>Compte pour les lignes {KEY_LABELS[target.key]}</label>
                <select id={`import-account-${target.key}`} value={mapping[target.key] ?? ""} onChange={(event) => setMapping((m) => ({ ...m, [target.key]: event.target.value }))}>
                  <option value="">Choisir…</option>
                  {accounts.filter((account) => accepts(account, target.key)).map((account) => <option key={account.id} value={account.id}>{account.name}</option>)}
                </select>
                {!accounts.some((account) => accepts(account, target.key)) && (
                  <button type="button" className="text-button" disabled={busy} onClick={() => void createAccount(target.key)}>
                    Créer le compte {KEY_LABELS[target.key]}
                  </button>
                )}
              </div>
            ))}
          </div>

          {preview.openings.length > 0 && (
            <>
              <h3>Positions d'ouverture</h3>
              <p className="muted-line">Vos avoirs dépassent l'historique importé. Ces parts seront ajoutées avant la première opération ; indiquez ce qu'elles vous ont coûté (par défaut, leur valeur actuelle).</p>
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Positions d'ouverture (défilement)">
                <CardTable>
                  <thead><tr><th scope="col">Dispositif</th><th scope="col">Fonds</th><th scope="col">Échéance</th><th scope="col">Parts</th><th scope="col">Coût (€)</th></tr></thead>
                  <tbody>
                    {preview.openings.map((o) => (
                      <tr key={o.index}>
                        <td>{KEY_LABELS[o.key]}</td><td>{o.name}</td><td>{o.unlock_date ? shortDay(o.unlock_date) : "Retraite"}</td><td>{quantity(o.units)}</td>
                        <td><input aria-label={`Coût de ${o.name}`} inputMode="decimal" value={costs[o.index] ?? ""} onChange={(event) => setCosts((c) => ({ ...c, [o.index]: event.target.value }))} /></td>
                      </tr>
                    ))}
                  </tbody>
                </CardTable>
              </div>
            </>
          )}

          {preview.positions.length > 0 && (
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Avoirs du relevé (défilement)">
              <CardTable aria-label="Avoirs du relevé">
                <thead><tr><th scope="col">Dispositif</th><th scope="col">Fonds</th><th scope="col">Échéance</th><th scope="col">Parts</th><th scope="col">VL</th></tr></thead>
                <tbody>
                  {preview.positions.map((line, index) => (
                    <tr key={index}><td>{KEY_LABELS[line.key]}</td><td>{line.name}</td><td>{line.unlock_date ? shortDay(line.unlock_date) : "Retraite"}</td><td>{quantity(line.units)}</td><td>{line.nav ? money(line.nav) : "—"}</td></tr>
                  ))}
                </tbody>
              </CardTable>
            </div>
          )}

          {preview.rows.length > 0 && (
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Lignes du fichier (défilement)">
              <CardTable aria-label="Lignes du fichier">
                <thead><tr><th scope="col">Ligne</th><th scope="col">Date</th><th scope="col">Compte</th><th scope="col">Type</th><th scope="col">Valeur</th><th scope="col">Quantité</th><th scope="col">Prix</th><th scope="col">Montant</th><th scope="col">État</th></tr></thead>
                <tbody>
                  {preview.rows.map((row) => (
                    <tr key={row.row_number} className={row.duplicate ? "row-muted" : undefined}>
                      <td>{row.row_number}</td>
                      <td>{shortDay(row.date)}{row.unlock_date && <small className="cell-sub">déblocage {shortDay(row.unlock_date)}</small>}</td>
                      <td>{KEY_LABELS[row.key]}</td>
                      <td>{KIND_LABELS[row.kind] ?? row.kind}</td>
                      <td>{row.name ?? row.isin ?? "—"}</td>
                      <td>{row.quantity ? quantity(row.quantity) : "—"}</td>
                      <td>{row.unit_price ? money(row.unit_price) : "—"}</td>
                      <td>{money(tradeAmount(row))}</td>
                      <td>{row.duplicate ? "Déjà importée" : "Nouvelle"}</td>
                    </tr>
                  ))}
                </tbody>
              </CardTable>
            </div>
          )}

          <div className="panel-actions import-actions">
            <button className="button button-quiet" type="button" onClick={() => void discard()} disabled={busy}>Annuler</button>
            <button className="button button-primary" type="button" onClick={() => void confirm()} disabled={!ready || busy}>Confirmer l'import</button>
          </div>
        </section>
      )}

      <ImportHistoryPage refreshKey={historyKey} onReverted={() => void reload()} />
    </>
  );
}
