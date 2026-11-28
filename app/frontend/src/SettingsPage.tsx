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
type MCPCheckStatus = "not_tested" | "not_discovered" | "checking" | "success" | "failed";
type MCPRole = { key: string; label: string; description: string };
type MCPAssignment = { server_id: string; tool: string };
type MCPTool = { name: string; description: string };
type MCPServer = {
  id: string;
  name: string;
  url: string;
  enabled: boolean;
  token_configured: boolean;
  api_key_configured: boolean;
  assignments: Record<string, string>;
  test_status: "not_tested" | "success" | "failed";
  test_error: string | null;
  discovery_status: "not_discovered" | "success" | "failed";
  tools: MCPTool[];
};
type MCPRegistry = {
  servers: MCPServer[];
  roles: MCPRole[];
  role_assignments: Record<string, MCPAssignment[]>;
};
type MCPAutoConfigureResponse = MCPRegistry & { unmatched_roles: string[] };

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

  useEffect(() => { void loadSettings(); void loadMCP(); }, []);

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

  const [mcp, setMcp] = useState<MCPRegistry>({ servers: [], roles: [], role_assignments: {} });
  const [roleAssignments, setRoleAssignments] = useState<Record<string, MCPAssignment[]>>({});
  const [newMcp, setNewMcp] = useState({ name: "", url: "", token: "", api_key: "" });
  const [mcpEdits, setMcpEdits] = useState<Record<string, {
    name: string;
    url: string;
    token: string;
    api_key: string;
    clear_api_key: boolean;
  }>>({});
  const [mcpFeedback, setMcpFeedback] = useState<Record<string, Feedback>>({});
  const [mcpBusy, setMcpBusy] = useState("");
  const [mcpAutoConfigureFeedback, setMcpAutoConfigureFeedback] = useState<Feedback | null>(null);

  async function loadMCP() {
    try {
      const response = await request<MCPRegistry>("/api/settings/mcp");
      setMcp(response);
      setRoleAssignments(response.role_assignments ?? {});
      setMcpEdits(Object.fromEntries(response.servers.map((server) => [server.id, {
        name: server.name,
        url: server.url,
        token: "",
        api_key: "",
        clear_api_key: false,
      }])));
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not load MCP settings." });
    }
  }

  async function testConnection(provider: "database" | "llm") {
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

  async function addMcpServer() {
    setMcpBusy("add");
    setFeedback(null);
    try {
      const result = await request<MCPRegistry>("/api/settings/mcp", {
        method: "POST",
        body: JSON.stringify(newMcp),
      });
      setNewMcp({ name: "", url: "", token: "", api_key: "" });
      await loadMCP();
      const added = result.servers[result.servers.length - 1];
      setFeedback({
        success: added?.test_status === "success",
        message: added?.test_status === "success"
          ? `MCP server added. ${added.tools.length} tools discovered; assign tools before enabling it.`
          : `MCP server saved, but its test/discovery failed: ${added?.test_error ?? "refresh the server to try again."}`,
      });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not add MCP server." });
    } finally {
      setMcpBusy("");
    }
  }

  async function refreshMcpServer(serverId: string) {
    setMcpBusy(serverId);
    setFeedback(null);
    setMcpFeedback((current) => {
      const next = { ...current };
      delete next[serverId];
      return next;
    });
    try {
      const result = await request<MCPRegistry>(`/api/settings/mcp/${serverId}/refresh`, { method: "POST" });
      const updated = result.servers.find((item) => item.id === serverId);
      setMcpFeedback((current) => ({
        ...current,
        [serverId]: {
          success: updated?.test_status === "success",
          message: updated?.test_error ?? `${updated?.tools.length ?? 0} tools discovered. Assign only tools that satisfy the displayed role.`,
        },
      }));
    } catch (error) {
      setMcpFeedback((current) => ({
        ...current,
        [serverId]: { success: false, message: error instanceof Error ? error.message : "Tool discovery failed." },
      }));
    } finally {
      await loadMCP();
      setMcpBusy("");
    }
  }

  async function saveMcpServer(server: MCPServer) {
    const edit = mcpEdits[server.id];
    if (!edit) return;
    setMcpBusy(server.id);
    setFeedback(null);
    try {
      await request(`/api/settings/mcp/${server.id}`, {
        method: "PUT",
        body: JSON.stringify({
          name: edit.name,
          url: edit.url,
          token: edit.token || undefined,
          api_key: edit.api_key || undefined,
          clear_api_key: edit.clear_api_key,
          enabled: server.enabled,
        }),
      });
      await loadMCP();
      setFeedback({
        success: true,
        message: "MCP server settings applied immediately. Endpoint or credential changes clear the saved test and tool catalog; refresh the server before assigning tools.",
      });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not save MCP settings." });
    } finally {
      setMcpBusy("");
    }
  }

  function changeRoleTool(role: string, index: number, patch: Partial<MCPAssignment>) {
    setRoleAssignments((current) => ({
      ...current,
      [role]: (current[role] ?? []).map((assignment, itemIndex) =>
        itemIndex === index ? { ...assignment, ...patch } : assignment),
    }));
  }

  function addRoleAlternate(role: string) {
    setRoleAssignments((current) => ({
      ...current,
      [role]: [...(current[role] ?? []), { server_id: "", tool: "" }],
    }));
  }

  function removeRoleTool(role: string, index: number) {
    setRoleAssignments((current) => ({
      ...current,
      [role]: (current[role] ?? []).filter((_, itemIndex) => itemIndex !== index),
    }));
  }

  async function saveRoleAssignments() {
    const assignments = Object.fromEntries(
      Object.entries(roleAssignments).map(([role, entries]) => [
        role,
        entries.filter((entry) => entry.server_id && entry.tool),
      ]),
    );
    setMcpBusy("assignments");
    try {
      const response = await request<MCPRegistry>("/api/settings/mcp/assignments", {
        method: "PUT",
        body: JSON.stringify({ role_assignments: assignments }),
      });
      setMcp(response);
      setRoleAssignments(response.role_assignments ?? {});
      setFeedback({ success: true, message: "Role tools saved. Only explicitly assigned tools on enabled servers are exposed to the configured LLM." });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not save role tools." });
    } finally {
      setMcpBusy("");
    }
  }

  async function autoConfigureMcpRoles() {
    const confirmed = window.confirm(
      "Automatically configure MCP role tools?\n\n" +
      "The saved catalogs from enabled MCP servers are used. Server/tool names and descriptions will be sent to your configured LLM provider; schemas and credentials are not included. " +
      "This sends data to an external provider and may use quota. " +
      "The resulting assignments will replace all saved role assignments. Any unmatched roles will be left unconfigured.\n\nContinue?",
    );
    if (!confirmed) return;

    setMcpBusy("auto-configure");
    setMcpAutoConfigureFeedback(null);
    try {
      const response = await request<MCPAutoConfigureResponse>("/api/settings/mcp/auto-configure", {
        method: "POST",
      });
      setMcp(response);
      setRoleAssignments(response.role_assignments ?? {});

      const matchedAssignments = response.roles.flatMap((role) =>
        (response.role_assignments?.[role.key] ?? []).map((assignment) => {
          const serverName = response.servers.find((server) => server.id === assignment.server_id)?.name ?? assignment.server_id;
          return `${role.label}: ${serverName} / ${assignment.tool}`;
        }),
      );
      const matchedSummary = matchedAssignments.length
        ? `Configured assignments: ${matchedAssignments.join("; ")}.`
        : "No role assignments were matched.";
      const unmatchedSummary = response.unmatched_roles.length
        ? ` Unmatched roles left unconfigured: ${response.unmatched_roles.join(", ")}.`
        : " All roles were matched.";
      setMcpAutoConfigureFeedback({ success: true, message: `${matchedSummary}${unmatchedSummary}` });
    } catch (error) {
      setMcpAutoConfigureFeedback({
        success: false,
        message: `${error instanceof Error ? error.message : "Could not automatically configure MCP roles."} Automatic configuration did not save new assignments; reload settings to review the current role assignments.`,
      });
    } finally {
      setMcpBusy("");
    }
  }

  async function updateMcpServer(server: MCPServer, update: Record<string, unknown>) {
    setMcpBusy(server.id);
    setFeedback(null);
    try {
      await request(`/api/settings/mcp/${server.id}`, { method: "PUT", body: JSON.stringify(update) });
      await loadMCP();
      setFeedback({ success: true, message: "MCP server setting applied immediately." });
    } catch (error) {
      await loadMCP();
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not update MCP server." });
    } finally {
      setMcpBusy("");
    }
  }

  async function removeMcpServer(serverId: string) {
    if (!window.confirm("Remove this MCP server and all of its role assignments?")) return;
    setMcpBusy(serverId);
    setFeedback(null);
    try {
      await request(`/api/settings/mcp/${serverId}`, { method: "DELETE" });
      await loadMCP();
      setFeedback({ success: true, message: "MCP server removed." });
    } catch (error) {
      setFeedback({ success: false, message: error instanceof Error ? error.message : "Could not remove MCP server." });
    } finally {
      setMcpBusy("");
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
        <p>Provider assignments apply immediately and are shared with scheduled collection through the durable settings database. Database target and backend bind settings require restart.</p>
      </div>

      {feedback && <div className={`settings-feedback ${feedback.success ? "success" : "failure"}`} role="status">{feedback.message}</div>}

      <div className="settings-test-panel panel">
        <div><h2>Connection checks</h2><p>Checks the application database and selected language model.</p></div>
        <div className="settings-test-actions">
          {([
            ["database", "Test database"],
            ["llm", "Test selected LLM"],
          ] as const).map(([provider, label]) => (
            <button key={provider} className="button button-quiet" onClick={() => void testConnection(provider)} disabled={Boolean(testing)}>
              {testing === provider ? "Checking…" : label}
            </button>
          ))}
        </div>
      </div>

      <section className="settings-group panel">
        <h2>Remote MCP providers</h2>
        <p>Adding a server tests and discovers tools; refresh to update its saved catalog. Assigning tools to application roles is a separate step.</p>
        <p>Only public HTTPS Streamable HTTP endpoints on port 443 are accepted. Discover tools and assign them explicitly to fixed application roles. Bearer credentials are encrypted and never returned.</p>
        <div className="settings-grid">
          <label className="setting-field">
            <span className="setting-label">Server name</span>
            <input value={newMcp.name} maxLength={80} onChange={(event) => setNewMcp({ ...newMcp, name: event.target.value })} />
          </label>
          <label className="setting-field">
            <span className="setting-label">HTTPS endpoint URL</span>
            <input type="url" value={newMcp.url} maxLength={2048} placeholder="https://mcp.example.com/mcp" onChange={(event) => setNewMcp({ ...newMcp, url: event.target.value })} />
          </label>
          <label className="setting-field">
            <span className="setting-label">API key (optional)</span>
            <input type="password" autoComplete="new-password" value={newMcp.api_key} maxLength={4096} onChange={(event) => setNewMcp({ ...newMcp, api_key: event.target.value })} />
            <small>Sent as an apikey query parameter for endpoints that expect it. The provider may log it; keep it out of the endpoint URL.</small>
          </label>
          <label className="setting-field">
            <span className="setting-label">Bearer token (optional)</span>
            <input type="password" autoComplete="new-password" value={newMcp.token} maxLength={4096} onChange={(event) => setNewMcp({ ...newMcp, token: event.target.value })} />
          </label>
        </div>
        <button className="button button-primary" onClick={() => void addMcpServer()} disabled={mcpBusy === "add" || !newMcp.name.trim() || !newMcp.url.trim()}>
          {mcpBusy === "add" ? "Adding…" : "Add MCP server"}
        </button>

        <section className="settings-group panel">
          <h3>Application roles and ordered tools</h3>
          <p>Each fixed role can use explicitly assigned tools from any configured server. On each request, only assigned tools from enabled servers are exposed to the configured LLM, which chooses and calls tools to provide the app's required result shape. Assignment order has no primary/fallback meaning.</p>
          <p>Automatic setup uses the saved tool catalog from enabled servers. Server/tool names and descriptions are sent to the configured LLM provider; schemas and credentials are not included. This sends metadata to the configured provider and may use quota. Its result replaces all saved role assignments; unmatched roles remain unconfigured.</p>
          <p className="settings-notice">No user authentication or authorization is configured for this settings page; same-origin checks are not user authentication. Keep it on a trusted private network.</p>
          <button
            className="button button-quiet"
            onClick={() => void autoConfigureMcpRoles()}
            disabled={Boolean(mcpBusy) || !mcp.servers.some((server) => server.enabled)}
            aria-busy={mcpBusy === "auto-configure"}
          >
            {mcpBusy === "auto-configure" ? "Configuring roles…" : "Automatically configure roles"}
          </button>
          {mcpBusy === "auto-configure" && (
            <p role="status" aria-live="polite" aria-atomic="true">
              Discovering tools and matching them to application roles. Please wait…
            </p>
          )}
          {!mcp.servers.some((server) => server.enabled) && <small>Enable at least one MCP server to use automatic setup.</small>}
          {mcpAutoConfigureFeedback && (
            <div
              className={`settings-feedback ${mcpAutoConfigureFeedback.success ? "success" : "failure"}`}
              role={mcpAutoConfigureFeedback.success ? "status" : "alert"}
              aria-live={mcpAutoConfigureFeedback.success ? "polite" : "assertive"}
            >
              {mcpAutoConfigureFeedback.message}
            </div>
          )}
          {mcp.roles.map((role) => {
            const assignments = roleAssignments[role.key] ?? [];
            return (
              <div className="settings-group" key={role.key}>
                <h4>{role.label}</h4>
                <small>{role.description}</small>
                {assignments.map((assignment, index) => {
                  const server = mcp.servers.find((item) => item.id === assignment.server_id);
                  const tools = server?.tools.map((tool) => tool.name) ?? [];
                  const autoConfiguring = mcpBusy === "auto-configure";
                  return (
                    <div className="settings-test-actions" key={`${role.key}-${index}`}>
                      <strong>{index === 0 ? "Primary" : `Alternate ${index}`}</strong>
                      <select
                        aria-label={`${role.label} tool ${index + 1} server`}
                        value={assignment.server_id}
                        disabled={autoConfiguring}
                        onChange={(event) => changeRoleTool(role.key, index, { server_id: event.target.value, tool: "" })}
                      >
                        <option value="">Select server</option>
                        {mcp.servers.map((item) => <option value={item.id} key={item.id}>{item.name}{item.enabled ? "" : " (disabled)"}</option>)}
                      </select>
                      <select
                        aria-label={`${role.label} tool ${index + 1}`}
                        value={assignment.tool}
                        disabled={!server || autoConfiguring}
                        onChange={(event) => changeRoleTool(role.key, index, { tool: event.target.value })}
                      >
                        <option value="">Select discovered tool</option>
                        {assignment.tool && !tools.includes(assignment.tool) && (
                          <option value={assignment.tool} disabled>{assignment.tool} (not in saved catalog)</option>
                        )}
                        {tools.map((tool) => <option value={tool} key={tool}>{tool}</option>)}
                      </select>
                      <button className="button button-quiet" onClick={() => setRoleAssignments((current) => {
                        const next = [...(current[role.key] ?? [])];
                        if (index > 0) [next[index - 1], next[index]] = [next[index], next[index - 1]];
                        return { ...current, [role.key]: next };
                      })} disabled={autoConfiguring || index === 0}>Move up</button>
                      <button className="button button-quiet" onClick={() => setRoleAssignments((current) => {
                        const next = [...(current[role.key] ?? [])];
                        if (index < next.length - 1) [next[index], next[index + 1]] = [next[index + 1], next[index]];
                        return { ...current, [role.key]: next };
                      })} disabled={autoConfiguring || index === assignments.length - 1}>Move down</button>
                      <button className="button button-quiet" onClick={() => removeRoleTool(role.key, index)} disabled={autoConfiguring}>Remove</button>
                      {server && !server.enabled && <small>Server disabled; this entry is not currently eligible for execution.</small>}
                    </div>
                  );
                })}
                <button className="button button-quiet" onClick={() => addRoleAlternate(role.key)} disabled={mcpBusy === "auto-configure"}>Add assigned tool</button>
              </div>
            );
          })}
          <button className="button button-primary" onClick={() => void saveRoleAssignments()} disabled={Boolean(mcpBusy)}>
            {mcpBusy === "assignments" ? "Saving…" : "Save ordered role tools"}
          </button>
        </section>

        {mcp.servers.length === 0 && <p>No MCP servers configured.</p>}
        {mcp.servers.map((server) => {
          const edit = mcpEdits[server.id];
          if (!edit) return null;
          const testStatus: MCPCheckStatus = mcpBusy === server.id ? "checking" : server.test_status;
          const discoveryStatus: MCPCheckStatus = mcpBusy === server.id ? "checking" : server.discovery_status;
          return (
            <article className="settings-group panel" key={server.id}>
              <div className="page-heading settings-heading">
                <div>
                  <h3>{server.name}</h3>
                  <small>{server.api_key_configured ? "API key configured" : "No API key"}</small>
                  <small>{server.enabled ? "Enabled" : "Disabled"} · {server.token_configured ? "Bearer token configured" : "No bearer token"}</small>
                </div>
                <div className="settings-test-actions">
                  <button className="button button-quiet" onClick={() => void refreshMcpServer(server.id)} disabled={Boolean(mcpBusy)}>
                    {mcpBusy === server.id ? "Testing & discovering…" : "Test & refresh tools"}
                  </button>
                  <button className="button button-quiet" onClick={() => void updateMcpServer(server, { enabled: !server.enabled })} disabled={Boolean(mcpBusy) || !server.enabled && (server.test_status !== "success" || server.discovery_status !== "success")}>
                    {server.enabled ? "Disable" : "Enable"}
                  </button>
                  <button className="button button-quiet" onClick={() => void removeMcpServer(server.id)} disabled={Boolean(mcpBusy)}>
                    Remove
                  </button>
                </div>
              </div>
              <div className="mcp-check-indicators" aria-label={`${server.name} test and discovery status`}>
                {([
                  ["test", "Test", testStatus],
                  ["discovery", "Tools", discoveryStatus],
                ] as const).map(([key, label, status]) => (
                  <span className="mcp-check-indicator" key={key}>
                    <i className={`mcp-status-dot ${status === "success" ? "ok" : status}`} aria-hidden="true" />
                    {label}: {status === "success" ? (label === "Tools" && server.tools.length === 0 ? "No tools" : "OK") : status === "failed" ? "Failed" : status === "checking" ? "Checking" : "Not checked"}
                  </span>
                ))}
              </div>
              {server.test_error && <div className="settings-feedback failure" role="alert">{server.test_error}</div>}
              {mcpFeedback[server.id] && (
                <div
                  className={`settings-feedback ${mcpFeedback[server.id].success ? "success" : "failure"}`}
                  role={mcpFeedback[server.id].success ? "status" : "alert"}
                >
                  {mcpFeedback[server.id].message}
                </div>
              )}
              <div className="settings-grid">
                <label className="setting-field">
                  <span className="setting-label">Server name</span>
                  <input value={edit.name} maxLength={80} onChange={(event) => setMcpEdits((items) => ({ ...items, [server.id]: { ...edit, name: event.target.value } }))} />
                </label>
                <label className="setting-field">
                  <span className="setting-label">HTTPS endpoint URL</span>
                  <input type="url" value={edit.url} maxLength={2048} onChange={(event) => setMcpEdits((items) => ({ ...items, [server.id]: { ...edit, url: event.target.value } }))} />
                </label>
                <label className="setting-field">
                  <span className="setting-label">Replace API key</span>
                  <input type="password" autoComplete="new-password" value={edit.api_key} maxLength={4096} disabled={edit.clear_api_key} placeholder={server.api_key_configured ? "Configured — blank keeps current key" : "Not configured"} onChange={(event) => setMcpEdits((items) => ({ ...items, [server.id]: { ...edit, api_key: event.target.value, clear_api_key: false } }))} />
                  {server.api_key_configured && <label><input type="checkbox" checked={edit.clear_api_key} onChange={(event) => setMcpEdits((items) => ({ ...items, [server.id]: { ...edit, api_key: "", clear_api_key: event.target.checked } }))} /> Clear saved API key</label>}
                </label>
                <label className="setting-field">
                  <span className="setting-label">Replace bearer token</span>
                  <input type="password" autoComplete="new-password" value={edit.token} maxLength={4096} placeholder={server.token_configured ? "Configured — blank keeps current token" : "Not configured"} onChange={(event) => setMcpEdits((items) => ({ ...items, [server.id]: { ...edit, token: event.target.value } }))} />
                </label>
              </div>
              <div className="settings-test-actions">
                <button className="button button-primary" onClick={() => void saveMcpServer(server)} disabled={Boolean(mcpBusy)}>
                  {mcpBusy === server.id ? "Saving…" : "Save MCP settings"}
                </button>
              </div>
            </article>
          );
        })}
      </section>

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
