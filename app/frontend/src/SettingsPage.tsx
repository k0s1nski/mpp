import { useEffect, useMemo, useState } from "react";

type Setting = {
  key: string;
  label: string;
  group: string;
  kind: "string" | "secret" | "integer" | "decimal" | "boolean" | "choice";
  value?: string | number | boolean | null;
  options: string[];
  configured: boolean;
  restart_required: boolean;
  pending_restart: boolean;
  description: string;
  minimum?: number | null;
  maximum?: number | null;
};

type Feedback = { success: boolean; message: string };

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail || "The settings request failed.");
  }
  return response.json() as Promise<T>;
}

export default function SettingsPage() {
  const [settings, setSettings] = useState<Setting[]>([]);
  const [values, setValues] = useState<Record<string, string | number | boolean>>({});
  const [secretDrafts, setSecretDrafts] = useState<Record<string, string>>({});
  const [clearSecrets, setClearSecrets] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState("");
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  const groups = useMemo(() => [...new Set(settings.map((setting) => setting.group))], [settings]);

  async function loadSettings() {
    setLoading(true);
    try {
      const response = await request<{ settings: Setting[] }>("/api/settings");
      setSettings(response.settings);
      setValues(Object.fromEntries(response.settings
        .filter((setting) => setting.kind !== "secret" && setting.value !== null && setting.value !== undefined)
        .map((setting) => [setting.key, setting.value as string | number | boolean])));
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not load settings." });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void loadSettings(); }, []);

  async function saveSettings() {
    setSaving(true);
    setFeedback(null);
    const submitted: Record<string, string | number | boolean> = { ...values };
    for (const [key, value] of Object.entries(secretDrafts)) {
      if (value.trim()) submitted[key] = value;
    }
    try {
      const result = await request<{ settings: Setting[] }>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ values: submitted, clear_secrets: clearSecrets }),
      });
      setSettings(result.settings);
      setValues(Object.fromEntries(result.settings
        .filter((setting) => setting.kind !== "secret" && setting.value !== null && setting.value !== undefined)
        .map((setting) => [setting.key, setting.value as string | number | boolean])));
      setSecretDrafts({});
      setClearSecrets([]);
      setFeedback({ success: true, message: "Configuration saved. Live settings are active now; restart-only settings are marked below." });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not save settings." });
    } finally {
      setSaving(false);
    }
  }

  async function testConnection(provider: "database" | "marketaux" | "alpha_vantage" | "llm") {
    setTesting(provider);
    setFeedback(null);
    try {
      const result = await request<{ success: boolean; message: string }>("/api/settings/test", {
        method: "POST",
        body: JSON.stringify({ provider }),
      });
      setFeedback({ success: result.success, message: result.message });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Connection test failed." });
    } finally {
      setTesting("");
    }
  }

  async function clearSecret(key: string) {
    if (!window.confirm("Remove the saved credential? An environment-provided value, if present, may still be used.")) return;
    setSaving(true);
    setFeedback(null);
    try {
      const result = await request<{ settings: Setting[] }>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ values: {}, clear_secrets: [key] }),
      });
      setSettings(result.settings);
      setSecretDrafts((drafts) => ({ ...drafts, [key]: "" }));
      setClearSecrets((keys) => keys.filter((item) => item !== key));
      setFeedback({ success: true, message: "Saved credential removed. Environment fallback may still be active." });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not remove credential." });
    } finally {
      setSaving(false);
    }
  }

  function renderSetting(setting: Setting) {
    const disabled = setting.key === "CONFIG_DATABASE_URL" || setting.key === "SETTINGS_ENCRYPTION_KEY";
    return (
      <label className="setting-field" key={setting.key}>
        <span className="setting-label">
          {setting.label}
          {setting.pending_restart && <em>Restart required</em>}
        </span>
        {setting.kind === "secret" ? (
          <div className="secret-control">
            <input
              type="password"
              autoComplete="new-password"
              value={secretDrafts[setting.key] ?? ""}
              placeholder={setting.configured ? "Configured — blank keeps the current value" : "Not configured"}
              onChange={(event) => {
                setSecretDrafts((drafts) => ({ ...drafts, [setting.key]: event.target.value }));
                setClearSecrets((keys) => keys.filter((item) => item !== setting.key));
              }}
              disabled={disabled}
            />
            {setting.configured && !disabled && (
              <button type="button" className="button button-quiet" onClick={() => void clearSecret(setting.key)} disabled={saving}>
                Clear
              </button>
            )}
          </div>
        ) : setting.kind === "choice" ? (
          <select
            value={String(values[setting.key] ?? "")}
            onChange={(event) => setValues((current) => ({ ...current, [setting.key]: event.target.value }))}
          >
            {setting.options.map((option) => <option value={option} key={option}>{option}</option>)}
          </select>
        ) : setting.kind === "boolean" ? (
          <select
            value={String(values[setting.key] ?? false)}
            onChange={(event) => setValues((current) => ({ ...current, [setting.key]: event.target.value === "true" }))}
          >
            <option value="true">Enabled</option>
            <option value="false">Disabled</option>
          </select>
        ) : (
          <input
            type={setting.kind === "integer" || setting.kind === "decimal" ? "number" : "text"}
            step={setting.kind === "decimal" ? "any" : setting.kind === "integer" ? "1" : undefined}
            min={setting.minimum ?? undefined}
            max={setting.maximum ?? undefined}
            value={String(values[setting.key] ?? "")}
            onChange={(event) => setValues((current) => ({
              ...current,
              [setting.key]: setting.kind === "integer" || setting.kind === "decimal" ? Number(event.target.value) : event.target.value,
            }))}
            disabled={disabled}
          />
        )}
        {setting.description && <small>{setting.description}</small>}
        {setting.restart_required && !setting.pending_restart && <small>Applied at process startup; changing this value requires a backend restart.</small>}
      </label>
    );
  }

  if (loading) return <section className="settings-page"><p>Loading configuration…</p></section>;

  return (
    <section className="settings-page">
      <div className="page-heading settings-heading">
        <div>
          <p className="eyebrow">APPLICATION <span>·</span> CONFIGURATION</p>
          <h1>Settings</h1>
          <p className="subtitle">Manage provider credentials and application behavior.</p>
        </div>
        <button className="button button-primary" onClick={() => void saveSettings()} disabled={saving}>
          {saving ? "Saving…" : "Save settings"}
        </button>
      </div>

      <div className="settings-notice">
        <strong>Private, trusted network only</strong>
        <p>This app has no login. Expose it only to trusted users and networks. Credentials are encrypted in the settings database and never returned to this page.</p>
        <p>Blank credential inputs preserve existing credentials. Use <b>Clear</b> for an explicit removal. Connection checks use currently saved values, do not save drafts, and may make network requests or consume provider quota.</p>
        <p>Safe provider/model/retry settings apply immediately. Database target and backend bind settings require restart. Collector jobs run in a separate process and continue using that process’s environment/configuration; restart and reconfigure the collector separately.</p>
      </div>

      {feedback && <div className={`settings-feedback ${feedback.success ? "success" : "failure"}`} role="status">{feedback.message}</div>}

      <div className="settings-test-panel panel">
        <div><h2>Connection checks</h2><p>Checks the active application database and saved provider configuration only.</p></div>
        <div className="settings-test-actions">
          {([
            ["database", "Test database"],
            ["marketaux", "Test Marketaux"],
            ["alpha_vantage", "Test Alpha Vantage"],
            ["llm", "Test selected LLM"],
          ] as const).map(([provider, label]) => (
            <button key={provider} className="button button-quiet" onClick={() => void testConnection(provider)} disabled={Boolean(testing)}>
              {testing === provider ? "Checking…" : label}
            </button>
          ))}
        </div>
      </div>

      {groups.map((group) => (
        <section className="settings-group panel" key={group}>
          <h2>{group}</h2>
          <div className="settings-grid">
            {settings.filter((setting) => setting.group === group).map(renderSetting)}
          </div>
        </section>
      ))}
    </section>
  );
}
