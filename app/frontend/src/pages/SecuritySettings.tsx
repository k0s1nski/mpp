import { useCallback, useEffect, useState } from "react";

import { errorMessage, request } from "../api";
import { useIsAdmin } from "../auth/currentUser";
import AddPhoneDialog from "../components/AddPhoneDialog";
import CardTable from "../components/CardTable";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import ConfirmDialog from "../components/ConfirmDialog";

type WebSession = { created_at: string; last_seen_at: string; user_agent: string | null; current: boolean };
type Device = { id: number; name: string; created_at: string; last_seen_at: string | null; last_address?: string | null };
/** Whether this page is open on the internal address, the only place that accepts a phone (ADR 0031). */
type Console = { allowed: boolean; reason: string | null; hosts: string[] };
type Sessions = { web_sessions: WebSession[]; devices: Device[] };
export type KeyStatus = { key: string; label: string; configured: boolean; description: string };

const when = (value: string | null) => (value ? new Date(value).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "—");

/** Réglages › Sécurité: the caller's open sessions and devices (with Révoquer), plus key status for admins. */
export default function SecuritySettings({ statuses = [] }: { statuses?: KeyStatus[] }) {
  const [sessions, setSessions] = useState<Sessions | null>(null);
  const [error, setError] = useState("");
  const [revoking, setRevoking] = useState<Device | null>(null);
  const [adding, setAdding] = useState(false);
  const [internal, setInternal] = useState<Console | null>(null);
  const isAdmin = useIsAdmin();
  const sensitive = useSensitiveAction(setError);

  const load = useCallback(async () => {
    try {
      setSessions(await request<Sessions>("/api/auth/sessions"));
    } catch (failure) {
      setError(errorMessage(failure, "Les sessions n'ont pas pu être chargées."));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (isAdmin) request<Console>("/api/pairing/console").then(setInternal).catch(() => setInternal(null));
  }, [isAdmin]);

  async function revoke(device: Device) {
    setRevoking(null);
    await sensitive.run(async (headers) => {
      await request(`/api/auth/devices/${device.id}`, { method: "DELETE", headers });
      await load();
    });
  }

  return (
    <section className="panel settings-group" aria-labelledby="group-security">
      <div className="panel-heading">
        <div>
          <h2 id="group-security">Sécurité</h2>
          <p className="panel-note">Connexion par mot de passe et double authentification obligatoire. Une session web expire après 30 minutes d'inactivité et au plus tard après 12 heures.</p>
          {internal && !internal.allowed && (
            <p className="panel-note">{internal.reason === "not_configured"
              ? "L'ajout de téléphones n'est pas configuré sur ce serveur."
              : `Un téléphone ne s'ajoute que depuis l'adresse interne${internal.hosts[0] ? ` : http://${internal.hosts[0]}` : ""}.`}</p>
          )}
        </div>
        {internal?.allowed && <button className="button button-primary" onClick={() => setAdding(true)}>Ajouter un téléphone</button>}
      </div>
      {error && <div className="alert" role="alert"><span>{error}</span></div>}
      {sessions && (
        <div className="table-scroll flat">
          <CardTable className="sessions-table">
            <thead><tr><th>Session ou appareil</th><th>Ouverte le</th><th>Dernière activité</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>
              {sessions.web_sessions.map((session, index) => (
                <tr key={`web-${index}`}>
                  <td><strong>{session.user_agent || "Navigateur"}</strong><span className="cell-sub">Navigateur{session.current ? " · cette session" : ""}</span></td>
                  <td>{when(session.created_at)}</td>
                  <td>{when(session.last_seen_at)}</td>
                  <td />
                </tr>
              ))}
              {sessions.devices.map((device) => (
                <tr key={device.id}>
                  <td><strong>{device.name}</strong><span className="cell-sub">Application Android{device.last_address ? ` · ${device.last_address}` : ""}</span></td>
                  <td>{when(device.created_at)}</td>
                  <td>{when(device.last_seen_at)}</td>
                  <td className="row-actions"><button className="text-button danger" onClick={() => setRevoking(device)}>Révoquer</button></td>
                </tr>
              ))}
            </tbody>
          </CardTable>
        </div>
      )}
      {statuses.length > 0 && (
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
      )}
      {revoking && (
        <ConfirmDialog title={`Révoquer ${revoking.name} ?`} confirmLabel="Révoquer" danger
          onConfirm={() => void revoke(revoking)} onClose={() => setRevoking(null)}>
          <p className="muted-line">Il perd l'accès tout de suite. Pour revenir, il devra être ajouté à nouveau depuis l'adresse interne.</p>
        </ConfirmDialog>
      )}
      {adding && <AddPhoneDialog onAdded={() => void load()} onClose={() => setAdding(false)} />}
      {sensitive.prompt}
    </section>
  );
}
