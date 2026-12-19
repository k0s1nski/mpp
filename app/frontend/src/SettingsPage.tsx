import { useCallback, useEffect, useMemo, useState } from "react";
import { errorMessage, request } from "./api";
import AppearanceSettings from "./theme/AppearanceSettings";

type SettingValue = string | number | boolean;

type Setting = {
  key: string;
  label: string;
  group: string;
  kind: "string" | "secret" | "integer" | "decimal" | "boolean" | "choice" | "status";
  value?: SettingValue | null;
  /** Absent for secrets: their environment fallback is never sent to the page. */
  default?: SettingValue | null;
  options: string[];
  configured: boolean;
  restart_required: boolean;
  description: string;
  minimum?: number | null;
  maximum?: number | null;
  /** "percent": stored as a fraction (0.2), shown and typed as a percentage (20). */
  unit?: "percent" | "days" | null;
  /** Show the field only while these other settings hold these values. */
  shown_when?: Record<string, string> | null;
};

type Feedback = { success: boolean; message: string };
type Parsed = { value: SettingValue; error?: undefined } | { value?: undefined; error: string };

const AI_GROUP = "Intelligence artificielle";
const SECURITY_GROUP = "Sécurité";
const GROUP_ORDER = ["Signaux", "Fiscalité", AI_GROUP];
const GROUP_NOTES: Record<string, string> = {
  Signaux: "Les seuils des règles qui composent chaque signal. Un signal reste une aide à la décision, pas un conseil.",
  Fiscalité: "Les taux utilisés pour calculer le montant net si vous vendez.",
  [AI_GROUP]: "Le modèle qui rédige les textes marqués « Texte généré par IA ».",
};
const OPTION_LABELS: Record<string, string> = { openai: "OpenAI", mistral: "Mistral", ollama: "Ollama (local)", true: "Activé", false: "Désactivé" };

const plainNumber = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 4, useGrouping: false });
const shortNumber = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });

function isNumeric(setting: Setting): boolean {
  return setting.kind === "integer" || setting.kind === "decimal";
}

function toDisplay(setting: Setting, value: number): number {
  return setting.unit === "percent" ? Math.round(value * 1_000_000) / 10_000 : value;
}

/** The text an input shows for a stored value. */
function toText(setting: Setting, value: SettingValue | null | undefined): string {
  if (value === null || value === undefined) return "";
  if (isNumeric(setting) && typeof value === "number") return plainNumber.format(toDisplay(setting, value));
  return String(value);
}

function unitLabel(setting: Setting): string {
  if (setting.unit === "percent") return "%";
  if (setting.unit === "days") return "jours";
  return "";
}

/** "31,4 %", "200 jours", "gpt-4o-mini". */
function describe(setting: Setting, value: SettingValue | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  if (isNumeric(setting) && typeof value === "number") {
    const unit = unitLabel(setting);
    return `${shortNumber.format(toDisplay(setting, value))}${unit ? ` ${unit}` : ""}`;
  }
  return OPTION_LABELS[String(value)] ?? String(value);
}

function rangeText(setting: Setting): string {
  if (setting.minimum == null || setting.maximum == null) return "";
  const unit = unitLabel(setting);
  return `entre ${shortNumber.format(toDisplay(setting, setting.minimum))} et ${shortNumber.format(toDisplay(setting, setting.maximum))}${unit ? ` ${unit}` : ""}`;
}

function parse(setting: Setting, text: string): Parsed {
  if (setting.kind === "choice" || setting.kind === "boolean") {
    return { value: setting.kind === "boolean" ? text === "true" : text };
  }
  const trimmed = text.trim();
  if (!trimmed) return { error: "Ce champ est obligatoire." };
  if (!isNumeric(setting)) return { value: trimmed };

  const number = Number(trimmed.replace(/[\s%]/g, "").replace(",", "."));
  if (!Number.isFinite(number)) return { error: "Saisissez un nombre." };
  if (setting.kind === "integer" && !Number.isInteger(number)) return { error: "Saisissez un nombre entier." };
  const value = setting.unit === "percent" ? Math.round(number * 10_000) / 1_000_000 : number;
  const tooLow = setting.minimum != null && value < setting.minimum - 1e-9;
  const tooHigh = setting.maximum != null && value > setting.maximum + 1e-9;
  if (tooLow || tooHigh) {
    const range = rangeText(setting);
    return { error: `Choisissez une valeur ${range}.` };
  }
  return { value };
}

function sameValue(a: SettingValue | null | undefined, b: SettingValue | null | undefined): boolean {
  if (typeof a === "number" && typeof b === "number") return Math.abs(a - b) < 1e-9;
  return a === b;
}

function draftsFrom(settings: Setting[]): Record<string, string> {
  return Object.fromEntries(settings
    .filter((setting) => setting.kind !== "secret" && setting.kind !== "status")
    .map((setting) => [setting.key, setting.kind === "boolean" ? String(setting.value ?? false) : toText(setting, setting.value)]));
}

export default function SettingsPage() {
  const [settings, setSettings] = useState<Setting[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const [secretDrafts, setSecretDrafts] = useState<Record<string, string>>({});
  const [replacing, setReplacing] = useState<string[]>([]);
  const [clearing, setClearing] = useState<string[]>([]);
  const [showErrors, setShowErrors] = useState(false);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [saveFeedback, setSaveFeedback] = useState<Feedback | null>(null);
  const [testFeedback, setTestFeedback] = useState<Feedback | null>(null);

  const apply = useCallback((next: Setting[]) => {
    setSettings(next);
    setDrafts(draftsFrom(next));
    setSecretDrafts({});
    setReplacing([]);
    setClearing([]);
    setShowErrors(false);
  }, []);

  const load = useCallback(async () => {
    setLoadError("");
    setSettings(null);
    try {
      apply((await request<{ settings: Setting[] }>("/api/settings")).settings);
    } catch (error) {
      setLoadError(errorMessage(error, "Les réglages n'ont pas pu être chargés."));
    }
  }, [apply]);

  useEffect(() => { void load(); }, [load]);

  // The current (possibly unsaved) value of a setting, used for shown_when.
  const current = useCallback((key: string) => drafts[key], [drafts]);
  const visible = useCallback((setting: Setting) => !setting.shown_when
    || Object.entries(setting.shown_when).every(([key, value]) => current(key) === value), [current]);

  const fields = useMemo(() => (settings ?? []).filter((setting) => setting.kind !== "status"), [settings]);

  const parsed = useMemo(() => Object.fromEntries(fields
    .filter((setting) => setting.kind !== "secret")
    .map((setting) => [setting.key, parse(setting, drafts[setting.key] ?? "")])), [fields, drafts]);

  /** Keys whose draft differs from what is saved (secrets: a new value typed, or removal asked). */
  const changed = useMemo(() => new Set(fields.filter((setting) => {
    if (setting.kind === "secret") return Boolean(secretDrafts[setting.key]?.trim()) || clearing.includes(setting.key);
    const result = parsed[setting.key];
    return result.error !== undefined ? drafts[setting.key] !== toText(setting, setting.value) : !sameValue(result.value, setting.value);
  }).map((setting) => setting.key)), [fields, parsed, drafts, secretDrafts, clearing]);

  const errors = useMemo(() => Object.fromEntries(fields
    .filter((setting) => setting.kind !== "secret" && visible(setting) && parsed[setting.key]?.error)
    .map((setting) => [setting.key, parsed[setting.key].error as string])), [fields, parsed, visible]);

  const changeCount = changed.size;
  const errorCount = Object.keys(errors).length;
  const aiChanged = fields.some((setting) => setting.group === AI_GROUP && changed.has(setting.key));

  // Unsaved changes: confirm before leaving the page or switching tabs.
  useEffect(() => {
    if (changeCount === 0) return;
    const message = "Vous avez des réglages non enregistrés. Quitter cette page les abandonne.";
    const beforeUnload = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    const onClick = (event: MouseEvent) => {
      const link = (event.target as Element | null)?.closest?.("a[href^='#']");
      if (link && link.getAttribute("href") !== "#/settings" && !window.confirm(message)) event.preventDefault();
    };
    window.addEventListener("beforeunload", beforeUnload);
    document.addEventListener("click", onClick, true);
    return () => {
      window.removeEventListener("beforeunload", beforeUnload);
      document.removeEventListener("click", onClick, true);
    };
  }, [changeCount]);

  // An error message is about the drafts it judged: editing them again replaces it with the change count.
  useEffect(() => {
    setSaveFeedback((current) => (current && !current.success ? null : current));
  }, [drafts, secretDrafts, clearing]);

  // A success message fades on its own; an error stays until the next action.
  useEffect(() => {
    if (!saveFeedback?.success) return;
    const timer = window.setTimeout(() => setSaveFeedback(null), 4000);
    return () => window.clearTimeout(timer);
  }, [saveFeedback]);

  async function save(): Promise<boolean> {
    setSaveFeedback(null);
    if (errorCount > 0) {
      setShowErrors(true);
      setSaveFeedback({ success: false, message: errorCount === 1 ? "Corrigez le champ signalé avant d'enregistrer." : `Corrigez les ${errorCount} champs signalés avant d'enregistrer.` });
      return false;
    }
    const values: Record<string, SettingValue> = {};
    for (const setting of fields) {
      if (!changed.has(setting.key)) continue;
      if (setting.kind === "secret") {
        const draft = secretDrafts[setting.key]?.trim();
        if (draft) values[setting.key] = draft;
      } else {
        const result = parsed[setting.key];
        if (result.error === undefined) values[setting.key] = result.value;
      }
    }
    setSaving(true);
    try {
      const result = await request<{ settings: Setting[] }>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ values, clear_secrets: clearing }),
      });
      apply(result.settings);
      setSaveFeedback({ success: true, message: "Réglages enregistrés. Ils s'appliquent dès maintenant." });
      return true;
    } catch (error) {
      setSaveFeedback({ success: false, message: errorMessage(error, "Les réglages n'ont pas pu être enregistrés.") });
      return false;
    } finally {
      setSaving(false);
    }
  }

  function discard() {
    if (settings) apply(settings);
    setSaveFeedback(null);
  }

  async function testConnection() {
    setTestFeedback(null);
    if (aiChanged && !(await save())) return;
    setTesting(true);
    try {
      const result = await request<Feedback>("/api/settings/test", { method: "POST", body: JSON.stringify({ provider: "llm" }) });
      setTestFeedback({
        success: result.success,
        message: result.success ? "Le modèle a répondu : la connexion fonctionne." : "Le modèle n'a pas répondu. Vérifiez le fournisseur, le modèle et la clé, puis réessayez.",
      });
    } catch (error) {
      setTestFeedback({ success: false, message: errorMessage(error, "Le test de connexion a échoué.") });
    } finally {
      setTesting(false);
    }
  }

  function setDraft(key: string, value: string) {
    setDrafts((current) => ({ ...current, [key]: value }));
  }

  function renderControl(setting: Setting, id: string, describedBy: string, invalid: boolean) {
    if (setting.kind === "choice" || setting.kind === "boolean") {
      const options = setting.kind === "boolean" ? ["true", "false"] : setting.options;
      return (
        <div className="segmented setting-choice" role="group" aria-labelledby={`${id}-label`}>
          {options.map((option) => (
            <button type="button" key={option} className={drafts[setting.key] === option ? "active" : ""}
              aria-pressed={drafts[setting.key] === option} onClick={() => setDraft(setting.key, option)}>
              {OPTION_LABELS[option] ?? option}
            </button>
          ))}
        </div>
      );
    }

    if (setting.kind === "secret") {
      if (clearing.includes(setting.key)) {
        return (
          <div className="secret-state">
            <span className="status-pill missing">Sera supprimée à l'enregistrement</span>
            <button type="button" className="text-button" onClick={() => setClearing((keys) => keys.filter((key) => key !== setting.key))}>Annuler</button>
          </div>
        );
      }
      if (setting.configured && !replacing.includes(setting.key)) {
        return (
          <div className="secret-state">
            <span className="status-pill fresh">Clé enregistrée</span>
            <button type="button" className="text-button" onClick={() => setReplacing((keys) => [...keys, setting.key])}>Remplacer</button>
            <button type="button" className="text-button danger" onClick={() => setClearing((keys) => [...keys, setting.key])}>Supprimer</button>
          </div>
        );
      }
      return (
        <div className="secret-control">
          <input id={id} type="password" autoComplete="new-password" aria-describedby={describedBy}
            placeholder={setting.configured ? "Nouvelle clé" : "Collez la clé ici"}
            value={secretDrafts[setting.key] ?? ""}
            onChange={(event) => setSecretDrafts((current) => ({ ...current, [setting.key]: event.target.value }))} />
          {setting.configured && (
            <button type="button" className="text-button" onClick={() => {
              setReplacing((keys) => keys.filter((key) => key !== setting.key));
              setSecretDrafts((current) => ({ ...current, [setting.key]: "" }));
            }}>Annuler</button>
          )}
        </div>
      );
    }

    const unit = unitLabel(setting);
    return (
      <div className={`input-unit${unit ? " has-unit" : ""}`}>
        <input id={id} type="text" inputMode={isNumeric(setting) ? (setting.kind === "integer" ? "numeric" : "decimal") : undefined}
          spellCheck={false} autoComplete="off" aria-invalid={invalid} aria-describedby={describedBy}
          value={drafts[setting.key] ?? ""} onChange={(event) => setDraft(setting.key, event.target.value)}
          onBlur={() => setShowErrors(true)} />
        {unit && <span aria-hidden="true">{unit}</span>}
      </div>
    );
  }

  function renderSetting(setting: Setting) {
    const id = `setting-${setting.key}`;
    const error = showErrors ? errors[setting.key] : undefined;
    const isChanged = changed.has(setting.key);
    const hasDefault = setting.kind !== "secret" && setting.default !== null && setting.default !== undefined && setting.default !== "";
    const atDefault = !hasDefault || sameValue(parsed[setting.key]?.value, setting.default);
    const meta = [hasDefault ? `Par défaut : ${describe(setting, setting.default)}` : "", rangeText(setting)].filter(Boolean).join(" · ");
    const describedBy = [error ? `${id}-error` : "", setting.description ? `${id}-help` : "", meta ? `${id}-meta` : ""].filter(Boolean).join(" ") || undefined;

    return (
      <div className={`setting-field${isChanged ? " changed" : ""}${error ? " invalid" : ""}`} key={setting.key}>
        <div className="setting-label">
          <label htmlFor={id} id={`${id}-label`}>{setting.label}</label>
          {isChanged && <span className="setting-changed">Modifié</span>}
        </div>
        {renderControl(setting, id, describedBy ?? "", Boolean(error))}
        {error && <p className="setting-error" id={`${id}-error`}>{error}</p>}
        {setting.description && <p className="setting-help" id={`${id}-help`}>{setting.description}</p>}
        {setting.kind === "secret" && <p className="setting-help">Chiffrée en base, jamais réaffichée sur cette page.</p>}
        {meta && (
          <p className="setting-meta" id={`${id}-meta`}>
            {meta}
            {!atDefault && setting.default !== undefined && setting.default !== null && (
              <button type="button" className="text-button" onClick={() => setDraft(setting.key, setting.kind === "boolean" ? String(setting.default) : toText(setting, setting.default))}>
                Rétablir
              </button>
            )}
          </p>
        )}
      </div>
    );
  }

  if (loadError) {
    return (
      <section className="settings-page">
        <div className="page-heading"><div><h1>Réglages</h1></div></div>
        <AppearanceSettings />
        <div className="alert" role="alert"><span>{loadError}</span></div>
        <button className="button button-quiet" onClick={() => void load()}>Réessayer</button>
      </section>
    );
  }

  if (!settings) {
    return (
      <section className="settings-page">
        <div className="page-heading"><div><h1>Réglages</h1></div></div>
        <div className="panel table-state">Chargement…</div>
      </section>
    );
  }

  const groups = [...new Set(fields.map((setting) => setting.group))]
    .sort((a, b) => (GROUP_ORDER.indexOf(a) + 1 || 99) - (GROUP_ORDER.indexOf(b) + 1 || 99));
  const statuses = settings.filter((setting) => setting.kind === "status");
  const busy = saving || testing;

  return (
    <section className={`settings-page${changeCount > 0 || saveFeedback ? " has-save-bar" : ""}`}>
      <div className="page-heading">
        <div>
          <h1>Réglages</h1>
          <p className="subtitle">Seuils des signaux, fiscalité et modèle d'IA. Les changements s'appliquent dès l'enregistrement.</p>
        </div>
      </div>

      <AppearanceSettings />

      {groups.map((group) => (
        <section className="panel settings-group" key={group} aria-labelledby={`group-${group}`}>
          <div className="panel-heading">
            <div>
              <h2 id={`group-${group}`}>{group}</h2>
              {GROUP_NOTES[group] && <p className="panel-note">{GROUP_NOTES[group]}</p>}
            </div>
          </div>
          <div className="settings-grid">
            {fields.filter((setting) => setting.group === group && visible(setting)).map(renderSetting)}
          </div>
          {group === AI_GROUP && (
            <div className="settings-test">
              <div className="settings-test-row">
                <button className="button button-quiet" onClick={() => void testConnection()} disabled={busy}>
                  {testing ? "Test en cours…" : aiChanged ? "Enregistrer et tester" : "Tester la connexion"}
                </button>
                <small>Envoie une courte requête au modèle choisi ; cela peut consommer du quota.</small>
              </div>
              {testFeedback && (
                <p className={`job-feedback ${testFeedback.success ? "success" : "error"}`} role="status">{testFeedback.message}</p>
              )}
            </div>
          )}
        </section>
      ))}

      <section className="panel settings-group" aria-labelledby="group-security">
        <div className="panel-heading">
          <div>
            <h2 id="group-security">{SECURITY_GROUP}</h2>
            <p className="panel-note">Connexion par mot de passe et double authentification obligatoire. Les clés de chiffrement restent des fichiers du serveur.</p>
          </div>
        </div>
        <dl className="settings-status">
          {statuses.map((setting) => (
            <div key={setting.key}>
              <dt>{setting.label}</dt>
              <dd>
                <span className={`status-pill ${setting.configured ? "fresh" : "missing"}`}>{setting.configured ? "Configurée" : "Absente"}</span>
                <small>{setting.description}</small>
              </dd>
            </div>
          ))}
        </dl>
      </section>

      {(changeCount > 0 || saveFeedback) && (
        <div className={`save-bar${saveFeedback ? (saveFeedback.success ? " success" : " error") : ""}`} role="region" aria-label="Enregistrement des réglages">
          <p role="status">
            {saveFeedback ? saveFeedback.message
              : changeCount === 1 ? "1 modification non enregistrée" : `${changeCount} modifications non enregistrées`}
          </p>
          {changeCount > 0 && (
            <div className="save-bar-actions">
              <button className="button button-quiet" onClick={discard} disabled={busy}>Annuler</button>
              <button className="button button-primary" onClick={() => void save()} disabled={busy}>
                {saving ? "Enregistrement…" : "Enregistrer"}
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
