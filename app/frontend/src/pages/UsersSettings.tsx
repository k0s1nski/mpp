import { useCallback, useEffect, useState, type FormEvent } from "react";

import { errorMessage, request, type AuthUser, type Role } from "../api";
import CardTable from "../components/CardTable";
import { roleLabels, useCurrentUser } from "../auth/currentUser";
import { useSensitiveAction } from "../auth/useSensitiveAction";
import ConfirmDialog from "../components/ConfirmDialog";

const ROLES: Role[] = ["admin", "member", "viewer"];

type Confirm = { title: string; label: string; danger?: boolean; text: string; action: (headers: Record<string, string>) => Promise<void> };

/** Réglages › Utilisateurs (admins only): invite, change role, disable, reset the 2FA. */
export default function UsersSettings() {
  const me = useCurrentUser();
  const [users, setUsers] = useState<AuthUser[]>([]);
  const [error, setError] = useState("");
  const [inviting, setInviting] = useState(false);
  const [form, setForm] = useState({ username: "", display_name: "", role: "member" as Role });
  const [link, setLink] = useState<string | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const sensitive = useSensitiveAction(setError);

  const load = useCallback(async () => {
    try {
      setUsers(await request<AuthUser[]>("/api/users"));
    } catch (failure) {
      setError(errorMessage(failure, "La liste des utilisateurs n'a pas pu être chargée."));
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  function patch(user: AuthUser, body: Partial<{ role: Role; disabled: boolean }>) {
    return async (headers: Record<string, string>) => {
      const updated = await request<AuthUser>(`/api/users/${user.id}`, { method: "PATCH", headers, body: JSON.stringify(body) });
      setUsers((current) => current.map((item) => (item.id === updated.id ? updated : item)));
    };
  }

  async function invite(event: FormEvent) {
    event.preventDefault();
    setError("");
    await sensitive.run(async (headers) => {
      const body = await request<{ user: AuthUser; invitation_token: string }>("/api/users", {
        method: "POST", headers, body: JSON.stringify({ ...form, username: form.username.trim(), display_name: form.display_name.trim() }),
      });
      setUsers((current) => [...current, body.user]);
      setLink(`${window.location.origin}${window.location.pathname}#/invitation/${body.invitation_token}`);
      setInviting(false);
      setForm({ username: "", display_name: "", role: "member" });
    });
  }

  async function runConfirmed() {
    if (!confirm) return;
    const action = confirm.action;
    setConfirm(null);
    await sensitive.run(action);
  }

  return (
    <section className="panel settings-group" aria-labelledby="group-users">
      <div className="panel-heading">
        <div>
          <h2 id="group-users">Utilisateurs</h2>
          <p className="panel-note">Chaque personne a son mot de passe et sa double authentification. Membre : ses comptes et ceux partagés avec lui. Lecture seule : consulte sans rien modifier.</p>
        </div>
        {!inviting && !link && <button className="button button-quiet button-small" onClick={() => setInviting(true)}>Inviter</button>}
      </div>
      {error && <div className="alert" role="alert"><span>{error}</span><button onClick={() => setError("")} aria-label="Fermer le message">×</button></div>}

      {inviting && (
        <form className="invite-form" onSubmit={(event) => void invite(event)}>
          <label htmlFor="invite-username">Identifiant</label>
          <input id="invite-username" required pattern="[A-Za-z0-9._\\-]+" maxLength={64} value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} />
          <label htmlFor="invite-name">Nom affiché</label>
          <input id="invite-name" required maxLength={128} value={form.display_name} onChange={(event) => setForm({ ...form, display_name: event.target.value })} />
          <label htmlFor="invite-role">Rôle</label>
          <select id="invite-role" value={form.role} onChange={(event) => setForm({ ...form, role: event.target.value as Role })}>
            {ROLES.map((role) => <option key={role} value={role}>{roleLabels[role]}</option>)}
          </select>
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={() => setInviting(false)}>Annuler</button>
            <button className="button button-primary">Créer l'invitation</button>
          </div>
        </form>
      )}

      {link && (
        <div className="invite-link notice">
          <label>Lien d'invitation<input readOnly value={link} onFocus={(event) => event.target.select()} /></label>
          <p>Envoyez ce lien à la personne : il fonctionne une seule fois, pendant 48 heures, et ne sera plus affiché.</p>
          <button className="button button-primary button-small" onClick={() => setLink(null)}>J'ai copié le lien</button>
        </div>
      )}

      <div className="table-scroll flat">
        <CardTable className="users-table">
          <thead><tr><th>Utilisateur</th><th>Rôle</th><th>Double authentification</th><th>Dernière connexion</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {users.map((user) => (
              <tr key={user.id} className={user.disabled ? "disabled-row" : undefined}>
                <td><strong>{user.display_name}</strong><span className="cell-sub">{user.username}{user.disabled ? " · désactivé" : ""}</span></td>
                <td>
                  <select aria-label={`Rôle de ${user.display_name}`} value={user.role} disabled={user.disabled}
                    onChange={(event) => void sensitive.run(patch(user, { role: event.target.value as Role }))}>
                    {ROLES.map((role) => <option key={role} value={role}>{roleLabels[role]}</option>)}
                  </select>
                </td>
                <td>{user.totp_enrolled ? "Configurée" : "En attente"}</td>
                <td>{user.last_login_at ? new Date(user.last_login_at).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" }) : "Jamais"}</td>
                <td className="row-actions">
                  {user.id !== me?.id && (user.disabled ? (
                    <button className="text-button" onClick={() => void sensitive.run(patch(user, { disabled: false }))}>Réactiver</button>
                  ) : (
                    <>
                      <button className="text-button" onClick={() => setConfirm({
                        title: `Réinitialiser la double authentification de ${user.display_name} ?`, label: "Réinitialiser",
                        text: "Ses sessions et appareils sont révoqués ; à sa prochaine connexion, il scanne un nouveau QR code.",
                        action: async (headers) => { await request(`/api/users/${user.id}/reset-totp`, { method: "POST", headers }); await load(); },
                      })}>Réinitialiser la 2FA</button>
                      <button className="text-button danger" onClick={() => setConfirm({
                        title: `Désactiver ${user.display_name} ?`, label: "Désactiver", danger: true,
                        text: "La personne ne peut plus se connecter ; ses sessions et appareils sont révoqués. Vous pourrez la réactiver.",
                        action: patch(user, { disabled: true }),
                      })}>Désactiver</button>
                    </>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </CardTable>
      </div>

      {confirm && (
        <ConfirmDialog title={confirm.title} confirmLabel={confirm.label} danger={confirm.danger}
          onConfirm={() => void runConfirmed()} onClose={() => setConfirm(null)}>
          <p className="muted-line">{confirm.text}</p>
        </ConfirmDialog>
      )}
      {sensitive.prompt}
    </section>
  );
}
